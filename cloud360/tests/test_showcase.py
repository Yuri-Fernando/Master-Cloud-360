from datetime import datetime, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from cloud360 import clouds, showcase

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
PROOFS = {"aws-aws": {"run_id": "cloud360-deploy-aws-aws-down-x", "status": "PASS", "finished_utc": "2026-12-08",
                      "action": "down", "passed": 5, "total": 5, "spend_brl": 0},
          "gcp-gcp": {"run_id": "g", "status": "PASS", "finished_utc": "2026-12-08", "passed": 4, "total": 4},
          "azure-azure": {"run_id": "z", "status": "PASS", "finished_utc": "2026-12-08", "passed": 4, "total": 4},
          "aws-floci": {"run_id": "f", "status": "PASS", "finished_utc": "2026-12-08", "passed": 3, "total": 3}}


class LeakTests(unittest.TestCase):
    def test_each_kind_of_leak_is_found(self):
        samples = {"secret_value": "AKIA" + "A" * 16, "email": "someone@example.com", "account_id": "id 123456789012 x",
                   "guid": "11111111-2222-3333-4444-555555555555", "local_path": "C:/Users/me/file"}
        for kind, text in samples.items():
            with self.subTest(kind=kind):
                self.assertIn(kind, showcase.leaks(json.dumps({"v": text})))

    def test_masked_values_and_hashes_are_clean(self):
        text = json.dumps({"a": "********9012", "g": "********-****-****-****-********5555",
                           "sha": "ab123456789012cd" * 4})
        self.assertEqual(showcase.leaks(text), [])

    def test_export_refuses_a_leaking_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(showcase, "_answer", return_value={"owner": "someone@example.com"}), \
                self.assertRaises(ValueError):
            showcase.export(Path(tmp))
            self.assertFalse((Path(tmp) / "snapshot.json").exists())


class ClassificationTests(unittest.TestCase):
    def test_switched_off_or_emulated_is_never_active_real(self):
        real, emu = {"mode": "real"}, {"mode": "emulator"}
        running = {"state": "RUNNING"}
        self.assertEqual(clouds.classify(real, running, None), "ACTIVE_REAL")
        self.assertEqual(clouds.classify(emu, running, None), "EMULATED")
        self.assertEqual(clouds.classify(real, None, {"status": "PASS"}), "OFF_AFTER_VALIDATION")
        self.assertEqual(clouds.classify(real, None, {"status": "FAIL"}), "ON_DEMAND")
        self.assertEqual(clouds.classify(emu, None, {"status": "PASS"}), "ON_DEMAND")

    def test_permanent_stack_never_expires(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = Path(tmp)
            data = showcase.oracle_live(NOW, "sa-saopaulo-1", "https://x.example:8443/", "abc")
            (live / "oci-oci.json").write_text(json.dumps(data), encoding="utf-8")
            view = clouds.view(accounts_path=showcase.ACCOUNTS, live=live, evidence=Path(tmp) / "none",
                               proofs=PROOFS, now=datetime(2030, 1, 1, tzinfo=timezone.utc))
        oci = view["providers"]["oci"]["accounts"][0]
        self.assertEqual((oci["state"], oci["classification"]), ("RUNNING", "ACTIVE_REAL"))
        self.assertEqual(len(view["legend"]), 6)


class ShowcaseServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        snapshot = {"schema": showcase.SCHEMA, "generated_utc": "2026-12-08T12:00:00+00:00", "git_sha": "abc123",
                    "routes": {"/api/v1/overview": {"ok": True}, "/api/v1/platform/storage": {"state": "NOT_IN_SHOWCASE"},
                               "/api/v1/platform/topology": showcase.UNAVAILABLE},
                    "catalog_state": [{"state": "READY"}, {"services": [
                        {"provider": "aws", "runtime_status": "X", "service_name": "Lambda", "id": "aws-lambda",
                         "category": "compute"}]}],
                    "inventory": {stage: {"all": {"runs": []}, "aws": {"runs": ["aws"]}} for stage in
                                  ("before", "visible", "after")},
                    "proofs": PROOFS}
        live = base / "live"
        live.mkdir()
        (live / "oci-oci.json").write_text(json.dumps(showcase.oracle_live(NOW, "sa-saopaulo-1", "", "abc123")),
                                           encoding="utf-8")
        showcase.ShowcaseHandler.snapshot, showcase.ShowcaseHandler.live_dir = snapshot, live
        showcase.ShowcaseHandler.deployment = {"mode": "showcase"}
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), showcase.ShowcaseHandler)
        cls.server.allowed_hosts = {"demo.example:8443"}
        Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def call(self, path, method="GET", host="demo.example:8443"):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host)
        conn.endheaders()
        response = conn.getresponse()
        body, headers = response.read(), dict(response.getheaders())
        conn.close()
        return response.status, headers, body

    def test_oracle_is_the_only_active_real_and_others_are_off_after_validation(self):
        status, headers, body = self.call("/api/v1/clouds")
        self.assertEqual(status, 200)
        classes = {a["id"]: a["classification"] for v in json.loads(body)["providers"].values() for a in v["accounts"]}
        self.assertEqual([k for k, v in classes.items() if v == "ACTIVE_REAL"], ["oci-vps"])
        for key in ("aws-lab", "gcp-lab", "azure-lab"):
            self.assertEqual(classes[key], "OFF_AFTER_VALIDATION")
        self.assertEqual(classes["aws-floci"], "ON_DEMAND")
        self.assertIn("Strict-Transport-Security", headers)

    def test_visitors_cannot_write_and_unknown_hosts_are_refused(self):
        self.assertEqual(self.call("/api/v1/clouds", "POST")[0], 405)
        self.assertEqual(self.call("/api/v1/clouds", "DELETE")[0], 405)
        self.assertEqual(self.call("/api/v1/clouds", host="evil.example")[0], 403)

    def test_routes_come_from_the_snapshot(self):
        self.assertEqual(json.loads(self.call("/api/v1/overview")[2]), {"ok": True})
        self.assertEqual(self.call("/api/v1/platform/topology")[0], 503)
        self.assertEqual(json.loads(self.call("/api/v1/inventory?provider=aws")[2]), {"runs": ["aws"]})
        self.assertEqual(json.loads(self.call("/api/v1/catalog/services?q=lambda")[2])["total"], 1)
        self.assertEqual(self.call("/api/v1/overview?x=1")[0], 400)


class BundleTests(unittest.TestCase):
    def test_import_closure_has_no_provisioning_or_test_code(self):
        files = [f.as_posix() for f in showcase.import_closure()]
        self.assertIn("cloud360/showcase.py", files)
        self.assertFalse([f for f in files if any(w in f for w in ("deploy", "proof", "capture", "tests"))])

    def test_showcase_accounts_have_no_profiles_or_project_ids(self):
        accounts = json.loads(showcase.ACCOUNTS.read_text(encoding="utf-8"))["accounts"]
        self.assertFalse([a for a in accounts if {"profile", "project", "subscription_alias"} & set(a)])
        self.assertEqual(showcase.leaks(json.dumps(accounts)), [])


if __name__ == "__main__":
    unittest.main()
