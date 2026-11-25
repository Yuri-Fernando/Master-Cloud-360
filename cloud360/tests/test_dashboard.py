from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import unittest
from unittest.mock import patch

from cloud360 import dashboard as dashboard


class DashboardViewTests(unittest.TestCase):
    def setUp(self):
        self.index = {"pr04": {"catalog": {"preview_sha256": "pinned"}}}
        self.preview = {"source_version": "v1", "source_sha256": "source-pin",
                        "capabilities": [], "relations": [], "services": [
                            {"service_name": "Cloud Storage", "category": "storage",
                             "provider": "gcp", "id": "gcp.object-storage",
                             "runtime_status": "DATA_PLANE_VERIFIED_LOCAL"},
                            {"service_name": "Pub/Sub", "category": "events",
                             "provider": "gcp", "id": "gcp.publish-subscribe",
                             "runtime_status": "NOT_VERIFIED"},
                        ]}

    def test_historical_catalog_filters_explicitly(self):
        with patch.object(dashboard.catalog, "source", side_effect=FileNotFoundError), \
             patch.object(dashboard.catalog, "read_json", return_value=self.preview) as read:
            result = dashboard.services_view(self.index, "provider=gcp&verified=1&q=CLOUD&page=1&limit=1")
        read.assert_called_once_with(dashboard.catalog.REGISTRY / "preview-v1.json", "pinned")
        self.assertEqual(result["catalog"]["state"], "HISTORICAL_PREVIEW")
        self.assertEqual(result["catalog"]["v2_state"], "MISSING_SOURCE")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["id"], "gcp.object-storage")

    def test_corrupt_preview_exposes_no_rows(self):
        with patch.object(dashboard.catalog, "source", side_effect=FileNotFoundError), \
             patch.object(dashboard.catalog, "read_json", side_effect=ValueError):
            result = dashboard.services_view(self.index, "")
        self.assertEqual(result["catalog"]["state"], "UNAVAILABLE")
        self.assertIsNone(result["catalog"]["services"])
        self.assertEqual(result["items"], [])

    def test_valid_v2_source_and_import_select_canonical(self):
        canonical = {**self.preview, "source_version": "v2", "canonical": True}
        with patch.object(dashboard.catalog, "source"), \
             patch.object(dashboard.catalog, "read_json", return_value=canonical), \
             patch.object(dashboard.catalog, "build", return_value=canonical):
            meta, result = dashboard.catalog_view(self.index)
        self.assertEqual((meta["state"], meta["v2_state"]), ("CANONICAL", "READY"))
        self.assertIs(result, canonical)

    def test_reject_invalid_or_repeated_filters(self):
        for query in ("provider=gcp&provider=aws", "limit=999", "page=0", "extra=1", "verified=true"):
            with self.subTest(query=query), self.assertRaises(ValueError):
                dashboard.services_view(self.index, query)

    def test_inventory_reports_historical_teardown_and_snapshot(self):
        run_id = "cloud360-pr04-gcp-123456789abc"
        run = {"run_id": run_id, "provider": "gcp", "status": "DATA_PLANE_VERIFIED_LOCAL",
               "checks": [{"name": "verify_docker_teardown", "status": "PASS"}],
               "inventory": {"gcs.bucket": [{"stage": "after", "status": "OBSERVED",
                   "observed_utc": "2026-11-24T19:00:00Z", "resources": [], "added": [], "removed": ["id"]}]}}
        index = {"pr04": {"inventory_runs": [{
            "run_id": run_id, "provider": "gcp", "status": run["status"], "sha256": "pinned",
            "artifact": f"_private/cloud360/evidence/pr04/{run_id}.json", "teardown_verified": True,
            "started_utc": "2026-11-24T18:00:00Z", "finished_utc": "2026-11-24T19:00:00Z"}]}}
        with patch.object(dashboard.catalog, "read_json", return_value=run) as read:
            view = dashboard.inventory_view(index, "gcp", "after")["runs"][0]
        read.assert_called_once_with(dashboard.ROOT / Path(index["pr04"]["inventory_runs"][0]["artifact"]), "pinned")
        self.assertEqual((view["state"], view["connection_state"]), ("HISTORICAL", "CLOSED"))
        self.assertEqual(view["observations"][0]["removed"], 1)
        self.assertEqual(view["observations"][0]["resources"], [])
        self.assertNotIn("artifact", view)
        with patch.object(dashboard.catalog, "read_json", side_effect=FileNotFoundError):
            unavailable = dashboard.inventory_view(index, "gcp", "after")["runs"][0]
        self.assertEqual(unavailable["state"], "EVIDENCE_MISSING")


class DashboardHTTPTests(unittest.TestCase):
    def test_loopback_http_surface_is_read_only(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                conn.request("GET", "/")
                page = conn.getresponse()
                self.assertEqual(page.status, 200)
                self.assertIn("connect-src 'self'", page.getheader("Content-Security-Policy"))
                self.assertIn(b"Cloud 360", page.read())

                conn.request("HEAD", "/")
                head = conn.getresponse()
                self.assertEqual(head.status, 200)
                self.assertGreater(int(head.getheader("Content-Length")), 0)
                self.assertEqual(head.read(), b"")

                conn.request("POST", "/api/v1/inventory")
                write = conn.getresponse()
                self.assertEqual(write.status, 405)
                self.assertEqual(write.getheader("Allow"), "GET, HEAD")
                write.read()

                conn.request("GET", "/", headers={"Host": "external.example"})
                wrong_host = conn.getresponse()
                self.assertEqual(wrong_host.status, 403)
                wrong_host.read()

                conn.request("GET", "/_private/cloud360/catalog/preview-v1.json")
                private = conn.getresponse()
                self.assertEqual(private.status, 404)
                private.read()
            finally:
                conn.close()
                server.shutdown()
                thread.join(timeout=5)
