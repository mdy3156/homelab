"""Compatibility entry point for uploading from a repository checkout."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from homelab_artifacts.cli import main

    main(["save", *sys.argv[1:]])
else:
    from homelab_artifacts.client import upload_artifact
