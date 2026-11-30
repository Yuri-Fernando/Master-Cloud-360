from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloud360 import model_manifest as handoff


class ModelManifestTests(unittest.TestCase):
    def setUp(self):
        self.prefix = "riskcredit/champion/20261130T150000Z"
        self.files = {name: name.encode() for name in handoff.SERVING_FILES}
        self.objects = {f"{self.prefix}/{name}": body for name, body in self.files.items()}
        self.manifest = {"model": "riskcredit-champion", "prefix": self.prefix,
                         "files": {key: handoff.digest(body) for key, body in self.objects.items()}}

    def test_actual_publisher_round_trip(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            handoff.stage(root, self.files)
            manifest, objects = handoff.publish_for_audit(root, self.prefix)
        self.assertEqual(handoff.verify_manifest(manifest, self.prefix, objects), self.files)

    def test_rejects_modified_and_unlisted_objects(self):
        key = next(iter(self.objects))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            handoff.verify_manifest(self.manifest, self.prefix, {**self.objects, key: b"altered"})
        with self.assertRaisesRegex(ValueError, "file set"):
            handoff.verify_manifest(self.manifest, self.prefix, {**self.objects, "other": b"new"})

    def test_rejects_missing_serving_file(self):
        key = next(iter(self.objects))
        self.objects.pop(key)
        self.manifest["files"].pop(key)
        with self.assertRaisesRegex(ValueError, "missing Credit Score"):
            handoff.verify_manifest(self.manifest, self.prefix, self.objects)

    def test_rejects_keys_outside_versioned_namespace(self):
        for key in (f"{self.prefix}/../model.json", "other/champion/model.json", f"{self.prefix}/manifest.json"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "invalid manifest object key"):
                self.manifest["files"][key] = handoff.digest(b"data")
                try:
                    handoff.verify_manifest(self.manifest, self.prefix, {**self.objects, key: b"data"})
                finally:
                    self.manifest["files"].pop(key)

    def test_rejects_invalid_schema(self):
        self.manifest["files"][next(iter(self.objects))] = "invalid"
        with self.assertRaisesRegex(ValueError, "schema mismatch"):
            handoff.verify_manifest(self.manifest, self.prefix, self.objects)
