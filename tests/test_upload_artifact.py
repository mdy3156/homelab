"""Exercise MLflow tag persistence with simulated Drive operations."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from scripts.upload_artifact import upload_artifact


class UploadArtifactTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.path = root / "epoch 1.bin"
        self.path.write_bytes(b"first artifact")
        self.enterContext(patch.dict(os.environ, MLFLOW_ALLOW_FILE_STORE="true"))
        self.client = MlflowClient(tracking_uri=(root / "tracking").as_uri())
        self.client.set_experiment_tag("0", "homelab.drive_folder_id", "folder-id")
        experiment = self.client.create_experiment("NameThatLLM")
        self.run_id = self.client.create_run(experiment, run_name="run0001").info.run_id
        self.drive_root = "gdrive,root_folder_id=folder-id:"
        self.directory = self.drive_root + "NameThatLLM/run0001"
        self.objects = {}
        self.writes = self.enterContext(patch("homelab_artifacts.client.subprocess.run", side_effect=self.rclone))
        self.enterContext(patch("homelab_artifacts.client.subprocess.check_output", side_effect=self.output))

    def rclone(self, args, check=False, **kwargs):
        op = args[1]
        if op == "lsjson":
            return subprocess.CompletedProcess(args, 0, self.output(args, text=True), "")
        if op == "copyto":
            self.assertNotIn(args[-1], self.objects)
            self.objects[args[-1]] = {
                "ID": f"file-{len(self.objects)}", "Size": Path(args[-2]).stat().st_size,
            }
        elif op == "moveto":
            self.assertIn("--no-check-dest", args)
            self.assertNotIn(args[-1], self.objects)
            self.objects[args[-1]] = self.objects.pop(args[-2])
        elif op == "deletefile":
            self.objects.pop(args[-1], None)
        else:
            self.fail(op)

    def output(self, args, text):
        if args[1] == "listremotes":
            return json.dumps([{"name": "gdrive", "type": "drive"}])
        self.assertEqual(args[1], "lsjson")
        directory = args[-1]
        self.assertIn(directory, [self.directory, self.drive_root])
        prefix = directory if directory == self.drive_root else directory + "/"
        return json.dumps([dict(item, Name=key[len(prefix):]) for key, item in self.objects.items()
                           if key.startswith(prefix) and "/" not in key[len(prefix):]])

    def upload(self, **kwargs):
        return upload_artifact(self.client, self.run_id, self.path, "gdrive", **kwargs)

    def tags(self):
        return self.client.get_run(self.run_id).data.tags

    def test_hierarchy_and_no_replacement(self):
        self.client.set_terminated(self.run_id)
        ref = self.upload()
        self.assertEqual(ref["path"], "NameThatLLM/run0001/epoch 1.bin")
        self.assertNotIn("sha256", ref)
        for data in (b"first artifact", b"other artifact"):
            self.path.write_bytes(data)
            with self.assertRaises(FileExistsError):
                self.upload()
        self.assertEqual(len(self.objects), 1)
        self.assertEqual(json.loads(self.tags()["artifacts.drive.file-0"]), ref)
        self.path = self.path.rename(self.path.with_name("best.bin"))
        self.assertNotEqual(self.upload()["file_id"], ref["file_id"])

    def test_client_environment_cannot_redirect_upload(self):
        with patch.dict(os.environ, ARTIFACT_DRIVE_FOLDER_ID="another-folder"):
            self.upload()
        self.assertIn(f"{self.directory}/{self.path.name}", self.objects)

    def test_invalid_team_folder_stops_before_drive_access(self):
        for value in ("", "other:folder"):
            self.client.set_experiment_tag("0", "homelab.drive_folder_id", value)
            with self.assertRaisesRegex(ValueError, "homelab.drive_folder_id"):
                self.upload()
        self.writes.assert_not_called()

    def test_transfer_failure_does_not_register(self):
        def fail_copy(args, **kwargs):
            if args[1] == "copyto":
                raise subprocess.CalledProcessError(1, "rclone")
            return self.rclone(args, **kwargs)

        self.writes.side_effect = fail_copy
        with self.assertRaises(subprocess.CalledProcessError):
            self.upload()
        self.assertFalse(any(k.startswith("artifacts.") for k in self.tags()))

    def test_registration_retry_requires_matching_id(self):
        with patch.object(self.client, "set_tag", side_effect=MlflowException("network error")):
            with self.assertRaises(MlflowException):
                self.upload()
        with self.assertRaises(ValueError):
            self.upload(register_id="wrong")
        self.writes.reset_mock()
        self.assertEqual(self.upload(register_id="file-0")["file_id"], "file-0")
        self.assertFalse(any(call.args[0][1] == "copyto" for call in self.writes.call_args_list))

    def test_wrong_size_does_not_publish_or_tag(self):
        def incomplete_copy(args, **kwargs):
            result = self.rclone(args, **kwargs)
            if args[1] == "copyto":
                self.objects[args[-1]]["Size"] = 0
            return result

        self.writes.side_effect = incomplete_copy
        with self.assertRaisesRegex(ValueError, "staged file"):
            self.upload()
        self.assertEqual(self.objects, {})
        self.assertNotIn("artifacts.drive.file-0", self.tags())

    def test_existing_legacy_tag_is_preserved(self):
        previous = json.dumps({"file_id": "legacy", "sha256": "old-digest"})
        self.client.set_tag(self.run_id, "weights.drive.legacy", previous)
        self.upload()
        self.assertEqual(self.tags()["weights.drive.legacy"], previous)

    def test_competing_upload_does_not_publish(self):
        def concurrent_copy(args, **kwargs):
            result = self.rclone(args, **kwargs)
            if args[1] == "copyto":
                self.objects[args[-1].rsplit("-", 1)[0] + "-competing"] = {"ID": "other"}
            return result

        self.writes.side_effect = concurrent_copy
        with self.assertRaises(FileExistsError):
            self.upload()
        self.assertEqual(list(self.objects.values()), [{"ID": "other"}])

    def test_missing_or_unsafe_run_rejected_before_writing(self):
        self.client.update_run(self.run_id, name="../test")
        with self.assertRaises(ValueError):
            self.upload()
        self.client.delete_run(self.run_id)
        with self.assertRaisesRegex(ValueError, "deleted"):
            self.upload()
        self.writes.assert_not_called()
