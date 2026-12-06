"""Exercise MLflow tag persistence with a simulated Drive upload."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from scripts.upload_weights import upload_weights


class UploadWeightsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.path = root / "epoch 1.bin"
        self.path.write_bytes(b"first checkpoint")
        self.enterContext(patch.dict(os.environ, MLFLOW_ALLOW_FILE_STORE="true"))
        self.client = MlflowClient(tracking_uri=(root / "tracking").as_uri())
        experiment = self.client.create_experiment("training")
        self.run_id = self.client.create_run(experiment).info.run_id
        self.objects = {}
        self.copy = self.enterContext(patch("scripts.upload_weights.subprocess.run", side_effect=self.copyto))
        self.enterContext(patch("scripts.upload_weights.subprocess.check_output", side_effect=self.rclone_output))

    def copyto(self, args, check):
        self.assertTrue(check)
        self.assertIn("--immutable", args)
        self.assertIn("--checksum", args)
        content = Path(args[-2]).read_bytes()
        sha256 = hashlib.sha256(content).hexdigest()
        self.assertEqual(args[-1], f"gdrive,root_folder_id=folder-id:{self.run_id}/{sha256}/{self.path.name}")
        self.objects.setdefault(args[-1], {
            "ID": f"file-{len(self.objects)}", "Size": len(content), "Hashes": {"sha256": sha256}
        })

    def rclone_output(self, args, text):
        if args[1] == "listremotes":
            return json.dumps([{"name": "gdrive", "type": "drive"}])
        self.assertEqual(args[1], "lsjson")
        return json.dumps(self.objects[args[-1]])

    def upload(self):
        return upload_weights(self.client, self.run_id, self.path, "gdrive", "folder-id")

    def tags(self):
        return self.client.get_run(self.run_id).data.tags

    def test_finished_run_keeps_multiple_versions_and_reuses_retry(self):
        self.client.set_terminated(self.run_id)
        first = self.upload()
        self.assertEqual(self.upload(), first)
        self.path.write_bytes(b"second checkpoint")
        second = self.upload()
        self.assertNotEqual(first["file_id"], second["file_id"])
        for ref in (first, second):
            self.assertEqual(json.loads(self.tags()[f"weights.drive.{ref['file_id']}"]), ref)
        self.assertEqual(len(self.objects), 2)
        self.assertEqual(self.client.list_artifacts(self.run_id), [])

    def test_upload_failure_leaves_no_tag(self):
        self.copy.side_effect = subprocess.CalledProcessError(1, "rclone")
        with self.assertRaises(subprocess.CalledProcessError):
            self.upload()
        self.assertFalse(any(k.startswith("weights.") for k in self.tags()))

    def test_remote_content_must_match_before_tagging(self):
        def corrupt_copy(args, check):
            self.copyto(args, check)
            self.objects[args[-1]]["Hashes"]["sha256"] = "0" * 64

        self.copy.side_effect = corrupt_copy
        with self.assertRaisesRegex(ValueError, "verification failed"):
            self.upload()
        self.assertFalse(any(k.startswith("weights.") for k in self.tags()))

    def test_retry_after_tag_failure(self):
        with patch.object(self.client, "set_tag", side_effect=MlflowException("network error")):
            with self.assertRaises(MlflowException):
                self.upload()
        self.assertFalse(any(k.startswith("weights.") for k in self.tags()))
        self.upload()
        self.assertEqual(len(self.objects), 1)
        self.assertIn("weights.drive.file-0", self.tags())

    def test_deleted_run_is_rejected_before_copy(self):
        self.client.delete_run(self.run_id)
        with self.assertRaisesRegex(ValueError, "deleted"):
            self.upload()
        self.copy.assert_not_called()
