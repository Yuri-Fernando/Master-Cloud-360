from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloud360 import activity_gold, dashboard


class ActivityGoldTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        root = patch.object(activity_gold.catalog, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        run_id = "cloud360-pr07-123456789abc"
        folder = activity_gold.EVIDENCE / run_id
        report = folder / "run.json"
        artifact = folder / "gold/customer_activity_daily.parquet"
        self.artifact = self.root / artifact
        self.artifact.parent.mkdir(parents=True)
        data = b"test parquet placeholder"
        self.artifact.write_bytes(data)
        self.amount = 9_007_199_254_740_993
        run = {"schema_version": 1, "status": "PASS", "real_cloud_spend_brl": 0,
               "run_id": run_id, "utc": "2026-11-25T13:00:00-03:00", "source_commit": "code-pin",
               "bronze_source": {"run_id": "bronze", "run_sha256": "source-pin"},
               "artifacts": [{"layer": "gold", "path": artifact.as_posix(), "rows": 1,
                              "sha256": sha256(data).hexdigest()}],
               "reconciliation": {"gold_rows": 1, "purchases": 2, "amount_minor": self.amount}}
        body = json.dumps(run).encode("utf-8")
        (self.root / report).write_bytes(body)
        self.index = {"pr06": {"artifact": "bronze.json", "sha256": "source-pin"},
                      "pr07": {"runs": [{**run, "artifact": report.as_posix(),
                                         "sha256": sha256(body).hexdigest()}]}}
        self.rows = [{"tenant_id": "synthetic", "activity_date": date(2026, 11, 25),
                      "purchases": 2, "unique_customers": 1, "amount_minor": self.amount}]

    def test_projects_exact_values_and_provenance(self):
        with patch.object(activity_gold, "gold_rows", return_value=self.rows):
            view = activity_gold.aggregates(self.index)
        self.assertEqual(view["state"], "HISTORICAL")
        self.assertEqual(view["totals"], {"groups": 1, "purchases": 2, "amount_minor": str(self.amount)})
        self.assertEqual(view["items"][0]["activity_date"], "2026-11-25")
        self.assertEqual(view["items"][0]["amount_minor"], str(self.amount))
        self.assertEqual(view["provenance"]["bronze_run_id"], "bronze")
        self.assertNotIn("_private", json.dumps(view))

    def test_rejects_changed_parquet_before_decode(self):
        self.artifact.write_bytes(b"altered")
        with patch.object(activity_gold, "gold_rows") as decode:
            view = activity_gold.aggregates(self.index)
        decode.assert_not_called()
        self.assert_hidden(view, "EVIDENCE_INVALID")

    def test_rejects_unreconciled_totals(self):
        self.rows[0]["amount_minor"] -= 1
        with patch.object(activity_gold, "gold_rows", return_value=self.rows):
            self.assert_hidden(activity_gold.aggregates(self.index), "EVIDENCE_INVALID")

    def test_absent_evidence_and_dependency_have_distinct_states(self):
        self.assert_hidden(activity_gold.aggregates({}), "NO_EVIDENCE")
        with patch.object(activity_gold, "gold_rows", side_effect=ImportError):
            self.assert_hidden(activity_gold.aggregates(self.index), "DEPENDENCY_UNAVAILABLE")
        self.artifact.unlink()
        self.assert_hidden(activity_gold.aggregates(self.index), "EVIDENCE_MISSING")

    def test_gold_route_rejects_query_parameters(self):
        with patch.object(dashboard.catalog, "read_json", return_value={}):
            self.assert_hidden(dashboard.api_view("/api/v1/data/activity/gold", ""), "NO_EVIDENCE")
            with self.assertRaises(ValueError):
                dashboard.api_view("/api/v1/data/activity/gold", "tenant=synthetic")

    def assert_hidden(self, view, state):
        self.assertEqual(view, {"state": state, "provenance": None, "totals": None, "items": []})
