"""Upload a finished checkpoint to Google Drive and record it on an MLflow run."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

from mlflow import MlflowClient
from mlflow.exceptions import MlflowException


def entries(directory):
    result = subprocess.run(["rclone", "lsjson", directory], capture_output=True, text=True)
    if result.returncode and result.returncode != 3:
        raise OSError(result.stderr.strip() or f"Cannot list Drive directory: {directory}")
    if result.returncode == 3:  # rclone: directory not found
        return []
    return json.loads(result.stdout)


def checkpoint_entries(directory, filename):
    return [item for item in entries(directory) if item["Name"] == filename]


def publish_checkpoint(path, root, relative_path, size):
    directory = root + relative_path.rsplit("/", 1)[0]
    if checkpoint_entries(directory, path.name):
        raise FileExistsError(f"Checkpoint already exists: {relative_path}")

    # Stage in the common root, even when the project/run folders don't exist yet.
    # The prefix identifies the destination path, not the checkpoint contents.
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
        if checkpoint_entries(directory, path.name):
            raise FileExistsError(f"Checkpoint already exists: {relative_path}")
        # Drive renames our staged object by ID. Do not let moveto replace a
        # destination object (Drive itself permits multiple files of one name).
        subprocess.run(["rclone", "moveto", "--no-check-dest", "--retries", "1",
                        staging, target], check=True)
    except (Exception, KeyboardInterrupt):
        subprocess.run(["rclone", "deletefile", staging], check=False)
        raise
    return staged[0]["ID"]


def upload_weights(client, run_id, path, remote, folder_id, *, register_id=None):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Expected a 32-character MLflow run ID.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", folder_id):
        raise ValueError("Expected the Drive folder ID from the folder URL.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", remote):
        raise ValueError("Expected an rclone remote name, e.g. gdrive.")
    if not path.is_file():
        raise ValueError(f"Expected a checkpoint file: {path}")

    run = client.get_run(run_id)
    if run.info.lifecycle_stage != "active":
        raise ValueError("The MLflow run has been deleted.")
    remotes = json.loads(subprocess.check_output(["rclone", "listremotes", "--json"], text=True))
    if not any(item["name"] == remote and item["type"] == "drive" for item in remotes):
        raise ValueError(f"Configure the Google Drive remote {remote!r} with rclone config.")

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
        file_id = publish_checkpoint(path, root, relative_path, size)
    elif re.fullmatch(r"[A-Za-z0-9_-]+", register_id):
        file_id = register_id
    else:
        raise ValueError("Expected a Google Drive file ID for --register-id.")
    matches = checkpoint_entries(directory, path.name)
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
    # One tag per Drive file keeps concurrent checkpoints independent.
    try:
        client.set_tag(run_id, f"weights.drive.{file_id}", json.dumps(reference, ensure_ascii=False),
                       synchronous=True)
    except MlflowException:
        print(f"Drive file saved. Retry tag registration with --register-id {file_id}.", file=sys.stderr)
        raise
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("file", type=Path)
    parser.add_argument("--remote", default="gdrive", help="rclone Drive remote (default: gdrive)")
    parser.add_argument("--folder-id", default=os.getenv("WEIGHTS_DRIVE_FOLDER_ID"))
    parser.add_argument("--register-id", help="register an existing Drive file ID without uploading")
    args = parser.parse_args()
    if not args.folder_id:
        parser.error("Set WEIGHTS_DRIVE_FOLDER_ID or pass --folder-id.")
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "")
    if not tracking_uri.startswith(("http://", "https://")):
        parser.error("Set MLFLOW_TRACKING_URI to the tracking server URL.")
    try:
        reference = upload_weights(MlflowClient(tracking_uri=tracking_uri), args.run_id,
                                   args.file, args.remote, args.folder_id, register_id=args.register_id)
    except (OSError, ValueError, subprocess.CalledProcessError, MlflowException) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(reference, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
