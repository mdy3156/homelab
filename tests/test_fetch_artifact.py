import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from homelab_artifacts import fetch_artifact, save_artifact


class FetchArtifactTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "artifacts"
        self.target = self.folder / "best.bin"
        self.run_id = "a" * 32
        self.run = Mock()
        self.run.info.lifecycle_stage = "active"
        self.run.data.tags = {"training": "done"}
        self.tag("id1")
        self.client = self.enterContext(patch("homelab_artifacts.client.tracking_client")).return_value
        self.client.get_run.return_value = self.run
        self.enterContext(patch("homelab_artifacts.client.check_remote"))
        self.copy = self.enterContext(patch("homelab_artifacts.client.subprocess.run", side_effect=self.download))

    def tag(self, file_id, **extra):
        ref = dict(file_id=file_id, name=self.target.name, size_bytes=4, **extra)
        self.run.data.tags[f"artifacts.drive.{file_id}"] = json.dumps(ref)

    def download(self, args, check):
        self.assertTrue(check)
        self.assertEqual(args[:5], ["rclone", "backend", "copyid", "--", "gdrive:"])
        Path(args[-1]).write_bytes(b"data")

    def fetch(self, **kwargs):
        return fetch_artifact(self.run_id, self.target.name, into=self.folder, **kwargs)

    def test_legacy_reference_and_no_overwrite(self):
        self.tag("id1", sha256="legacy field")
        self.run.data.tags["weights.drive.id1"] = self.run.data.tags.pop("artifacts.drive.id1")
        self.assertEqual(self.fetch(), self.target)
        self.assertEqual(self.target.read_bytes(), b"data")
        with self.assertRaises(FileExistsError):
            self.fetch()
        self.copy.assert_called_once()

    def test_old_and_new_tag_for_one_file_resolve_once(self):
        self.run.data.tags["weights.drive.id1"] = self.run.data.tags["artifacts.drive.id1"]
        self.assertEqual(self.fetch().read_bytes(), b"data")

    def test_ambiguous_name_requires_file_id(self):
        self.tag("id2", path="experiment/run/best.bin")
        with self.assertRaisesRegex(ValueError, "Multiple"):
            self.fetch()
        self.copy.assert_not_called()
        self.fetch(file_id="id2")
        self.assertEqual(self.copy.call_args.args[0][-2], "id2")

    def test_failed_or_short_download_is_not_published(self):
        def fail(args, check):
            Path(args[-1]).write_bytes(b"x")
            raise subprocess.CalledProcessError(1, args)
        self.copy.side_effect = fail
        with self.assertRaises(subprocess.CalledProcessError):
            self.fetch()
        self.copy.side_effect = lambda args, check: Path(args[-1]).write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "size"):
            self.fetch()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_concurrent_download_preserves_first_result(self):
        def race(args, check):
            self.download(args, check)
            self.target.write_bytes(b"first writer")
        self.copy.side_effect = race
        with self.assertRaises(FileExistsError):
            self.fetch()
        self.assertEqual(self.target.read_bytes(), b"first writer")
        self.assertEqual(list(self.folder.iterdir()), [self.target])

    def test_bad_reference_or_unsafe_name_never_downloads(self):
        with self.assertRaises(ValueError):
            fetch_artifact(self.run_id, "../bad", into=self.folder)
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.fetch(file_id="missing")
        self.run.data.tags["artifacts.drive.id1"] = json.dumps(
            {"name": self.target.name, "file_id": "another", "size_bytes": 4}
        )
        with self.assertRaisesRegex(ValueError, "Invalid artifact tag"):
            self.fetch()
        self.copy.assert_not_called()

    def test_save_uses_configured_folder_and_shared_upload(self):
        with patch.dict("os.environ", ARTIFACT_DRIVE_FOLDER_ID="team-folder"):
            with patch("homelab_artifacts.client.upload_artifact") as upload:
                self.assertIs(save_artifact(self.run_id, self.target), upload.return_value)
                upload.assert_called_once_with(self.client, self.run_id, self.target, "gdrive",
                                               "team-folder", register_id=None)
