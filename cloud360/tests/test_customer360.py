from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from cloud360.activity_medallion import to_gold
from cloud360.customer360 import api_path, build_snapshot, insights


class Customer360SnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "fixture.sqlite"
        self.uri = self.path.as_uri() + "?mode=ro&immutable=1"
        first = datetime(2026, 11, 29, 2, tzinfo=timezone.utc)
        last = datetime(2026, 12, 1, 3, tzinfo=timezone.utc)
        self.rows = [
            {"tenant_id": tenant, "event_id": event, "customer_id": "customer-1",
             "activity_date": time.date(), "event_time": time, "amount_minor": amount}
            for tenant, event, time, amount in (
                ("tenant-a", "event-1", first, 19),
                ("tenant-a", "event-2", last, 31),
                ("tenant-b", "event-1", last, 1000),
            )
        ]

    def test_insights_aggregate_only_the_requested_tenant_and_customer(self):
        build_snapshot(self.path, self.rows, to_gold(self.rows))
        result = insights(self.uri, "tenant-a", "customer-1")
        self.assertEqual((result["purchases"], result["amount_minor"], result["active_days"]), (2, "50", 2))
        self.assertLess(result["first_purchase_utc"], result["last_purchase_utc"])
        self.assertEqual(insights(self.uri, "tenant-b", "customer-1")["amount_minor"], "1000")
        self.assertIsNone(insights(self.uri, "tenant-x", "customer-1"))
        self.assertIsNone(insights(self.uri, "tenant-a", "customer-2"))

    def test_duplicate_identity_and_gold_mismatch_are_rejected(self):
        gold = to_gold(self.rows)
        gold[0]["amount_minor"] += 1
        with self.assertRaisesRegex(ValueError, "differs from Gold"):
            build_snapshot(self.path, self.rows, gold)
        with self.assertRaises(sqlite3.IntegrityError):
            build_snapshot(self.path.with_name("duplicates.sqlite"), self.rows * 2, gold)

    def test_api_path_escapes_path_and_query_values(self):
        self.assertEqual(api_path("tenant&test", "customer/name"),
                         "/customer/customer%2Fname/insights?tenant_id=tenant%26test")


class Customer360MetricsTests(unittest.TestCase):
    def test_metrics_use_route_templates_and_never_identifiers(self):
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from cloud360 import customer360

        with TemporaryDirectory() as folder:
            path = Path(folder) / "c360.sqlite"
            time = datetime(2026, 11, 29, 2, tzinfo=timezone.utc)
            rows = [{"tenant_id": "tenant-a", "event_id": "event-1", "customer_id": "customer-secret-9",
                     "activity_date": time.date(), "event_time": time, "amount_minor": 19}]
            build_snapshot(path, rows, to_gold(rows))
            customer360.record_pipeline(rows, rows, to_gold(rows))
            server = ThreadingHTTPServer(("127.0.0.1", 0), customer360.Customer360Handler)
            server.database = path.as_uri() + "?mode=ro&immutable=1"
            server.example = ("tenant-a", "customer-secret-9")
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                def get(target):
                    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    connection.request("GET", target)
                    response = connection.getresponse()
                    body = response.read()
                    connection.close()
                    return response.status, body

                self.assertEqual(get(api_path("tenant-a", "customer-secret-9"))[0], 200)
                self.assertEqual(get(api_path("tenant-a", "nobody"))[0], 404)
                status, metrics = get("/metrics")
            finally:
                server.shutdown()
                server.server_close()
        text = metrics.decode()
        self.assertEqual(status, 200)
        self.assertIn('cloud360_http_requests_total{code="2xx",route="/customer/{id}/insights"}', text)
        self.assertIn('cloud360_customer360_lookups_total{result="not_found"}', text)
        self.assertIn('cloud360_pipeline_records{stage="gold"} 1.0', text)
        self.assertIn("cloud360_customer360_query_seconds_count", text)
        self.assertNotIn("customer-secret-9", text)
        self.assertNotIn("tenant-a", text)
