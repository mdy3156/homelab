"""Save and fetch artifacts using MLflow run tags and Google Drive file IDs."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
from tempfile import TemporaryDirectory

from mlflow import MlflowClient, get_tracking_uri
from mlflow.exceptions import MlflowException


def tracking_client(tracking_uri=None):
    uri = tracking_uri or get_tracking_uri()
    if not uri.startswith(("http://", "https://")):
        raise ValueError("Set MLFLOW_TRACKING_URI to the tracking server URL.")
    return MlflowClient(tracking_uri=uri)


def check_remote(remote):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", remote):
        raise ValueError("Expected an rclone remote name, e.g. gdrive.")
    remotes = json.loads(subprocess.check_output(["rclone", "listremotes", "--json"], text=True))
    if not any(item["name"] == remote and item["type"] == "drive" for item in remotes):
        raise ValueError(f"Configure the Google Drive remote {remote!r} with rclone config.")


def entries(directory):
    result = subprocess.run(["rclone", "lsjson", directory], capture_output=True, text=True)
    if result.returncode and result.returncode != 3:
        raise OSError(result.stderr.strip() or f"Cannot list Drive directory: {directory}")
    if result.returncode == 3:  # rclone: directory not found
        return []
    return json.loads(result.stdout)


def artifact_entries(directory, filename):
    return [item for item in entries(directory) if item["Name"] == filename]


def publish_artifact(path, root, relative_path, size):
    directory = root + relative_path.rsplit("/", 1)[0]
    if artifact_entries(directory, path.name):
        raise FileExistsError(f"Artifact already exists: {relative_path}")

    # Stage in the common root, even when the project/run folders don't exist yet.
    # The prefix identifies the destination path, not the artifact contents.
    prefix = f".upload-{uuid.uuid5(uuid.NAMESPACE_URL, relative_path).hex}-"
    staging_name = prefix + uuid.uuid4().hex
    staging = root + staging_name
    target = root + relative_path
    try:
        subprocess.run(["rclone", "copyto", "--immutable", str(path.absolute()), staging], check=True)
        listing = entries(root)
        for item in listing:
            if item["Name"].startswith(prefix) and item["Name"] != staging_name:
                raise FileExistsError(f"Another upload is using {relative_path}.")
        staged = [item for item in listing if item["Name"] == staging_name]
        if len(staged) != 1 or not staged[0].get("ID") or staged[0].get("Size") != size:
            raise ValueError("Drive did not confirm the staged file.")
        if artifact_entries(directory, path.name):
            raise FileExistsError(f"Artifact already exists: {relative_path}")
        # Drive renames our staged object by ID. Do not let moveto replace a
        # destination object (Drive itself permits multiple files of one name).
        subprocess.run(["rclone", "moveto", "--no-check-dest", "--retries", "1",
                        staging, target], check=True)
    except (Exception, KeyboardInterrupt):
        subprocess.run(["rclone", "deletefile", staging], check=False)
        raise
    return staged[0]["ID"]


def upload_artifact(client, run_id, path, remote, folder_id, *, register_id=None):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Expected a 32-character MLflow run ID.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", folder_id):
        raise ValueError("Expected the Drive folder ID from the folder URL.")
    if not path.is_file():
        raise ValueError(f"Expected an artifact file: {path}")

    run = client.get_run(run_id)
    if run.info.lifecycle_stage != "active":
        raise ValueError("The MLflow run has been deleted.")
    check_remote(remote)

    project = client.get_experiment(run.info.experiment_id).name
    parts = (project, run.info.run_name, path.name)
    for name in parts:
        if (not name or name in {".", ".."} or "/" in name or "\\" in name
                or any(ord(c) < 32 for c in name) or name.startswith(".upload-")):
            raise ValueError(f"Expected a single Drive path component, got {name!r}.")

    root = f"{remote},root_folder_id={folder_id}:"
    relative_path = "/".join(parts)
    directory = f"{root}{project}/{run.info.run_name}"
    size = path.stat().st_size
    if register_id is None:
        file_id = publish_artifact(path, root, relative_path, size)
    elif re.fullmatch(r"[A-Za-z0-9_-]+", register_id):
        file_id = register_id
    else:
        raise ValueError("Expected a Google Drive file ID for --register-id.")
    matches = artifact_entries(directory, path.name)
    if len(matches) != 1:
        raise ValueError(f"Expected one Drive file at {relative_path}. The run was not tagged.")
    stored = matches[0]
    if (stored.get("IsDir") or stored.get("Size") != size or stored.get("ID") != file_id
            or not re.fullmatch(r"[A-Za-z0-9_-]+", file_id)):
        raise ValueError("Drive verification failed. The run was not tagged.")

    reference = {
        "file_id": file_id,
        "url": f"https://drive.google.com/open?id={file_id}",
        "name": path.name,
        "path": relative_path,
        "size_bytes": size,
    }
    # One tag per Drive file keeps concurrent artifacts independent.
    try:
        client.set_tag(run_id, f"artifacts.drive.{file_id}", json.dumps(reference, ensure_ascii=False),
                       synchronous=True)
    except MlflowException:
        print(f"Drive file saved. Retry tag registration with --register-id {file_id}.", file=sys.stderr)
        raise
    return reference


def save_artifact(run_id, path, *, remote="gdrive", folder_id=None, tracking_uri=None, register_id=None):
    """Upload an artifact and return the reference stored in the MLflow run tag."""
    folder_id = folder_id or os.getenv("ARTIFACT_DRIVE_FOLDER_ID")
    if not folder_id:
        raise ValueError("Set ARTIFACT_DRIVE_FOLDER_ID or pass folder_id.")
    return upload_artifact(tracking_client(tracking_uri), run_id, Path(path), remote, folder_id,
                          register_id=register_id)


def fetch_artifact(run_id, name, *, into=".", remote="gdrive", tracking_uri=None, file_id=None):
    """Download a named run artifact by Drive ID and return its new local Path."""
    if (not isinstance(name, str) or not name or name in {".", ".."}
            or Path(name).name != name or "/" in name or "\\" in name or "\0" in name):
        raise ValueError("Expected one artifact filename.")
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Expected a 32-character MLflow run ID.")
    target = Path(into) / name
    if os.path.lexists(target):
        raise FileExistsError(f"Destination already exists: {target}")

    run = tracking_client(tracking_uri).get_run(run_id)
    if run.info.lifecycle_stage != "active":
        raise ValueError("The MLflow run has been deleted.")
    candidates = {}
    # Old and new tags can both refer to the same Drive file.
    prefixes = ("artifacts.drive.", "weights.drive.")
    for key, value in run.data.tags.items():
        if not key.startswith(prefixes):
            continue
        tag_id = key.split(".", 2)[2]
        if file_id is not None and tag_id != file_id:
            continue
        ref = json.loads(value)
        if not isinstance(ref, dict):
            raise ValueError(f"Invalid artifact tag: {key}")
        if ref.get("name") == name:
            if (ref.get("file_id") != tag_id or not re.fullmatch(r"[A-Za-z0-9_-]+", tag_id)
                    or type(ref.get("size_bytes")) is not int or ref["size_bytes"] < 0):
                raise ValueError(f"Invalid artifact tag: {key}")
            candidates[tag_id] = ref
    if not candidates:
        raise ValueError(f"No matching artifact named {name!r} on run {run_id}.")
    if len(candidates) > 1:
        ids = ", ".join(candidates)
        raise ValueError(f"Multiple artifacts named {name!r}. Specify a file ID: {ids}")

    ref = next(iter(candidates.values()))
    check_remote(remote)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".artifacts-", dir=target.parent) as temp:
        download = Path(temp).absolute() / "artifact"
        subprocess.run(["rclone", "backend", "copyid", "--", f"{remote}:", ref["file_id"],
                        str(download)], check=True)
        if download.stat().st_size != ref["size_bytes"]:
            raise ValueError("Downloaded artifact size does not match its MLflow tag.")
        # Same filesystem. link publishes the complete file and atomically fails
        # if another process created the destination during the transfer.
        os.link(download, target)
    return target
