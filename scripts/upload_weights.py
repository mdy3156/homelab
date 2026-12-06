"""Upload a finished checkpoint to Google Drive and record it on an MLflow run."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from mlflow import MlflowClient
from mlflow.exceptions import MlflowException


def upload_weights(client, run_id, path, remote, folder_id):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Expected a 32-character MLflow run ID.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", folder_id):
        raise ValueError("Expected the Drive folder ID from the folder URL.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", remote):
        raise ValueError("Expected an rclone remote name, e.g. gdrive.")
    if not path.is_file():
        raise ValueError(f"Expected a checkpoint file: {path}")

    if client.get_run(run_id).info.lifecycle_stage != "active":
        raise ValueError("The MLflow run has been deleted.")
    remotes = json.loads(subprocess.check_output(["rclone", "listremotes", "--json"], text=True))
    if not any(item["name"] == remote and item["type"] == "drive" for item in remotes):
        raise ValueError(f"Configure the Google Drive remote {remote!r} with rclone config.")

    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    sha256 = digest.hexdigest()
    target = f"{remote},root_folder_id={folder_id}:{run_id}/{sha256}/{path.name}"
    subprocess.run(
        ["rclone", "copyto", "--immutable", "--checksum", str(path.absolute()), target],
        check=True,
    )
    stored = json.loads(subprocess.check_output(
        ["rclone", "lsjson", "--stat", "--hash-type", "sha256", target], text=True
    ))
    file_id = stored.get("ID", "")
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]+", file_id)
        or stored.get("Size") != size
        or stored.get("Hashes", {}).get("sha256") != sha256
    ):
        raise ValueError("Drive verification failed. The run was not tagged.")

    reference = {
        "file_id": file_id,
        "url": f"https://drive.google.com/open?id={file_id}",
        "name": path.name,
        "size_bytes": size,
        "sha256": sha256,
    }
    # One tag per Drive file keeps concurrent checkpoints independent.
    client.set_tag(run_id, f"weights.drive.{file_id}", json.dumps(reference, ensure_ascii=False),
                   synchronous=True)
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("file", type=Path)
    parser.add_argument("--remote", default="gdrive", help="rclone Drive remote (default: gdrive)")
    parser.add_argument("--folder-id", default=os.getenv("WEIGHTS_DRIVE_FOLDER_ID"))
    args = parser.parse_args()
    if not args.folder_id:
        parser.error("Set WEIGHTS_DRIVE_FOLDER_ID or pass --folder-id.")
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "")
    if not tracking_uri.startswith(("http://", "https://")):
        parser.error("Set MLFLOW_TRACKING_URI to the tracking server URL.")
    try:
        reference = upload_weights(MlflowClient(tracking_uri=tracking_uri), args.run_id,
                                   args.file, args.remote, args.folder_id)
    except (OSError, ValueError, subprocess.CalledProcessError, MlflowException) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(reference, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
