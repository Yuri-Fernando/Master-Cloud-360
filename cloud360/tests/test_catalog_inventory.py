from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloud360 import catalog
from cloud360.inventory import InventoryRun


class CatalogTests(unittest.TestCase):
    def test_duplicate_service_ids_are_rejected(self):
        row = {"provider": "gcp", "equivalence_group": "object-storage", "id": "gcp.object-storage",
               "service_name": "Cloud Storage", "category": "storage", "priority": 1}
        with self.assertRaisesRegex(ValueError, "duplicate service ID"):
            catalog.normalize_services([row, row])

    def test_catalog_import_uses_the_v2_source(self):
        with patch.object(catalog, "source", side_effect=FileNotFoundError("missing v2")) as source:
            with self.assertRaises(FileNotFoundError):
                catalog.build("v2")
        source.assert_called_once_with("v2")

    def test_proofs_require_hash_and_all_operations(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            artifact = root / "_private/cloud360/evidence/run.json"
            artifact.parent.mkdir(parents=True)
            common = {"run_id": "cloud360-fixture", "source_commit": "local-test",
                      "image": "floci-fixture", "image_digests": ["fixture:digest"],
                      "status": "DATA_PLANE_VERIFIED_LOCAL"}
            raw = {**common, "provider": "gcp", "real_cloud_spend_brl": 0,
                   "checks": [{"name": step, "status": "PASS"}
                              for step in (*catalog.STORAGE, "verify_docker_teardown")]}
            entry = {**common, "artifact": artifact.relative_to(root).as_posix(),
                     "started_utc": "2026-11-24T00:00:00Z", "teardown_verified": True}
            index = {"pr02": {"storage_runs": []}, "pr03": {"runs": [entry]}}

            def write():
                body = json.dumps(raw).encode()
                artifact.write_bytes(body)
                entry["sha256"] = sha256(body).hexdigest()

            with patch.object(catalog, "ROOT", root):
                write()
                self.assertEqual(set(catalog.operation_proofs(index)), {"gcp.object-storage"})
                raw["checks"].pop(0)
                write()
                self.assertEqual(catalog.operation_proofs(index), {})
                artifact.write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError, "unexpected SHA-256"):
                    catalog.operation_proofs(index)


    def test_oci_storage_and_queue_proofs_need_every_step(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            artifact = root / "_private/cloud360/evidence/run.json"
            artifact.parent.mkdir(parents=True)
            common = {"run_id": "cloud360-oci-fixture", "source_commit": "local-test", "image": "floci-oci-fixture",
                      "image_digests": ["fixture:digest"], "status": "DATA_PLANE_VERIFIED_LOCAL"}
            steps = [*catalog.STORAGE, *catalog.QUEUE, "verify_docker_teardown"]
            raw = {**common, "provider": "oci", "real_cloud_spend_brl": 0,
                   "checks": [{"name": step, "status": "PASS"} for step in steps]}
            body = json.dumps(raw).encode()
            artifact.write_bytes(body)
            entry = {**common, "artifact": artifact.relative_to(root).as_posix(), "sha256": sha256(body).hexdigest(),
                     "started_utc": "2026-12-03T00:00:00Z", "teardown_verified": True}
            with patch.object(catalog, "ROOT", root):
                proofs = catalog.operation_proofs({"pr02": {"storage_runs": [entry]}, "pr03": {"runs": []}})
                self.assertEqual(set(proofs), {"oci.object-storage", "oci.queue"})
                raw["checks"] = [row for row in raw["checks"] if row["name"] != "verify_message_in_dlq"]
                body = json.dumps(raw).encode()
                artifact.write_bytes(body)
                entry["sha256"] = sha256(body).hexdigest()
                proofs = catalog.operation_proofs({"pr02": {"storage_runs": [entry]}, "pr03": {"runs": []}})
                self.assertEqual(set(proofs), {"oci.object-storage"})

    def test_oci_compose_service_is_loopback_mocked_and_has_no_docker_socket(self):
        text = (Path(catalog.ROOT) / "cloud360/compose/storage.yml").read_text(encoding="utf-8")
        block = text.split("  floci-oci:", 1)[1].split("\nnetworks:", 1)[0]
        self.assertIn("image: floci/floci-oci:0.8.0", block)
        self.assertIn("host_ip: 127.0.0.1", block)
        self.assertNotIn("docker.sock", block)
        for service in ("STREAMING", "FUNCTIONS", "COMPUTE", "OKE", "DATABASE"):
            self.assertIn(f'FLOCI_OCI_SERVICES_{service}_MOCK: "true"', block)


class InventoryTests(unittest.TestCase):
    def test_observations_are_deduplicated_and_diff_is_stable(self):
        entries = {}
        inv = InventoryRun("gcp", "owned-run", entries)
        inv.observe("gcs.bucket", lambda: [], "before")
        inv.observe("gcs.bucket", lambda: ["fixture", "fixture"], "visible", expected="fixture")
        inv.observe("gcs.bucket", lambda: [], "after")
        before, visible, after = entries["gcs.bucket"]
        self.assertTrue(visible["stable_on_repeat"])
        self.assertEqual(len(visible["resources"]), 1)
        self.assertEqual(visible["added"], after["removed"])
        self.assertEqual(before["resources"], after["resources"])

    def test_failed_discovery_preserves_last_good_snapshot(self):
        entries = {}
        inv = InventoryRun("aws", "owned-run", entries)
        inv.observe("s3.bucket", lambda: ["observed"], "before")

        def offline():
            raise TimeoutError("fixture timeout")

        with self.assertRaises(TimeoutError):
            inv.observe("s3.bucket", offline, "visible", expected="observed")
        old, stale = entries["s3.bucket"]
        self.assertEqual(old["resources"][0]["name"], "observed")
        self.assertEqual(stale["status"], "STALE")
        self.assertEqual(stale["last_good_stage"], "before")
