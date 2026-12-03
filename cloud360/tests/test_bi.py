import json
from pathlib import Path
import unittest

from cloud360 import bi, bi_proof
from tools import lab

ROOT = Path(__file__).resolve().parents[2]


class BiModelTests(unittest.TestCase):
    def test_literals_escape_quotes_and_types(self):
        self.assertEqual(bi.literal("O'Brien"), "'O''Brien'")
        self.assertEqual(bi.literal("x'); DROP SCHEMA bi; --"), "'x''); DROP SCHEMA bi; --'")
        self.assertEqual((bi.literal(None), bi.literal(True), bi.literal(3), bi.literal(0.5)), ("NULL", "TRUE", "3", "0.5"))

    def test_load_script_grants_select_only_and_forces_read_only(self):
        data = {table: [] for table in bi.COLUMNS}
        script = bi.load_sql(data, "s3cr'et")
        self.assertTrue(script.startswith("BEGIN;") and script.rstrip().endswith("COMMIT;"))
        self.assertIn("PASSWORD 's3cr''et'", script)
        self.assertIn("GRANT SELECT ON ALL TABLES IN SCHEMA bi TO bi_reader", script)
        self.assertIn("default_transaction_read_only = on", script)
        grants = [line for line in script.splitlines() if line.startswith("GRANT")]
        self.assertFalse(any(word in line for line in grants for word in ("INSERT", "UPDATE", "DELETE", "ALL PRIVILEGES",
                                                                         "CREATE")))
        self.assertIn("CHECK (billed_cost_brl = 0)", script)

    def test_collect_refuses_missing_evidence(self):
        with self.assertRaises(ValueError):
            bi.collect({})

    def test_inserts_follow_column_order(self):
        sql = bi.insert("tenant_quota", [{"tenant": "t", "quota_rps": 50, "admitted_rps": 50.1}], bi.COLUMNS["tenant_quota"])
        self.assertIn("(tenant, quota_rps, admitted_rps) VALUES\n('t', 50, 50.1);", sql)


class BiProvisioningTests(unittest.TestCase):
    def test_every_panel_reads_the_bi_datasource_with_sql_on_schema_bi(self):
        dashboard = json.loads(bi_proof.DASHBOARD.read_text(encoding="utf-8"))
        self.assertEqual(dashboard["uid"], "cloud360-bi")
        for panel in dashboard["panels"]:
            with self.subTest(panel=panel["title"]):
                self.assertEqual(panel["datasource"]["uid"], "cloud360-bi")
                sql = panel["targets"][0]["rawSql"]
                self.assertIn("FROM bi.", sql)
                self.assertFalse(any(word in sql.upper() for word in ("INSERT ", "UPDATE ", "DELETE ", "DROP ")))

    def test_datasource_uses_reader_and_env_secret(self):
        text = (ROOT / "cloud360/labs/observability/grafana/provisioning/datasources/datasources.yml").read_text(
            encoding="utf-8")
        block = text.split("uid: cloud360-bi", 1)[1]
        self.assertIn("user: bi_reader", block)
        self.assertIn("password: $CLOUD360_BI_READER_PASSWORD", block)
        self.assertIn("CLOUD360_BI_READER_PASSWORD", lab.SECRET_NAMES)

    def test_grafana_frame_parsing(self):
        payload = {"results": {"A": {"frames": [{"schema": {"fields": [{"name": "a"}, {"name": "b"}]},
                                                 "data": {"values": [[1, 2], ["x", "y"]]}}]}}}
        self.assertEqual(bi_proof.frame_rows(payload), [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}])
        self.assertEqual(bi_proof.frame_rows({"results": {}}), [])


if __name__ == "__main__":
    unittest.main()
