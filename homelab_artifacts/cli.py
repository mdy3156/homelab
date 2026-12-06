"""Command-line interface for the team artifact client."""
import argparse
import json
import subprocess

from mlflow.exceptions import MlflowException

from . import fetch_artifact, save_artifact


def main(argv=None):
    parser = argparse.ArgumentParser(prog="homelab-artifacts")
    commands = parser.add_subparsers(dest="command", required=True)
    save = commands.add_parser("save", help="upload an artifact and register it on a run")
    save.add_argument("run_id")
    save.add_argument("file")
    save.add_argument("--folder-id", help="defaults to ARTIFACT_DRIVE_FOLDER_ID")
    save.add_argument("--register-id", help="register an existing Drive file ID without uploading")
    fetch = commands.add_parser("fetch", help="download a registered artifact")
    fetch.add_argument("run_id")
    fetch.add_argument("name", help="artifact filename as recorded in MLflow")
    fetch.add_argument("--into", default=".", help="destination directory")
    fetch.add_argument("--file-id", help="select one of several legacy references with the same name")
    for command in (save, fetch):
        command.add_argument("--remote", default="gdrive", help="rclone Drive remote name")
    args = parser.parse_args(argv)
    try:
        if args.command == "save":
            ref = save_artifact(args.run_id, args.file, remote=args.remote, folder_id=args.folder_id,
                               register_id=args.register_id)
            print(json.dumps(ref, ensure_ascii=False, indent=2))
        else:
            print(fetch_artifact(args.run_id, args.name, into=args.into, remote=args.remote,
                                file_id=args.file_id))
    except (OSError, ValueError, subprocess.CalledProcessError, MlflowException) as exc:
        parser.exit(1, f"{exc}\n")
