import json
from pathlib import Path
import random
import unittest

from cloud360 import activity_stream_proof as stream
from cloud360 import customer_activity as activity
from cloud360.activity_medallion import to_silver
from contracts.validate import validate

ROOT = Path(__file__).resolve().parents[2]


class SyntheticStreamTests(unittest.TestCase):
    def setUp(self):
        self.batch1, self.batch2 = stream.synthetic_events("t", random.Random(7))

    def test_events_are_contract_valid_unique_and_silver_ready(self):
        events = self.batch1 + self.batch2
        self.assertEqual([len(self.batch1), len(self.batch2)], list(stream.BATCH_SIZES))
        self.assertEqual(len({(e["tenant_id"], e["event_id"]) for e in events}), len(events))
        self.assertTrue(all(validate(activity.CONTRACT, event) == [] for event in events))
        self.assertEqual(len(to_silver(events)), len(events))

    def test_batch2_adds_a_new_day_and_late_events_for_an_existing_one(self):
        days1 = {event["event_time"][:10] for event in self.batch1}
        days2 = {event["event_time"][:10] for event in self.batch2}
        self.assertEqual(len(days1 | days2), 3)
        self.assertTrue(days1 & days2)

    def test_silver_invalid_events_pass_the_contract_but_not_silver(self):
        for event in stream.silver_invalid("t", self.batch1[0]):
            with self.subTest(event=event["event_id"]):
                self.assertEqual(validate(activity.CONTRACT, event), [])
                with self.assertRaises(ValueError):
                    to_silver([event])

    def test_noise_keeps_order_sensitive_messages_on_the_original_key(self):
        noise = stream.stream_noise("t", self.batch1)
        original = self.batch1[0]
        conflict = [row for row in noise if row[3] == "IDENTITY_CONFLICT"]
        self.assertEqual(conflict[0][1], f"{original['tenant_id']}:{original['customer_id']}")
        self.assertEqual(sorted(row[3] for row in noise if row[2] == "quarantined"),
                         ["IDENTITY_CONFLICT", "INVALID_JSON", "SCHEMA_REJECTED", "SIZE_LIMIT"])
        self.assertEqual(sum(row[2] == "duplicate" for row in noise), stream.REPUBLISHED)


class IsolationTests(unittest.TestCase):
    def test_spark_runs_without_network_and_broker_is_loopback_only(self):
        source = (ROOT / "cloud360/activity_stream_proof.py").read_text(encoding="utf-8")
        self.assertIn('"--network", "none"', source)
        self.assertTrue(stream.BOOTSTRAP.startswith("127.0.0.1:"))
        compose = (ROOT / "cloud360/labs/compose.yml").read_text(encoding="utf-8")
        redpanda = compose.split("  redpanda:", 1)[1].split("\n  postgres:", 1)[0]
        self.assertIn('ports: ["127.0.0.1:19092:9092"]', redpanda)

    def test_spark_job_refuses_schema_drift_and_never_rounds_amounts(self):
        job = (ROOT / "cloud360/labs/spark/activity_delta.py").read_text(encoding="utf-8")
        self.assertIn('"spark.databricks.delta.schema.autoMerge.enabled", "false"', job)
        self.assertIn('"AMOUNT_PRECISION"', job)
        self.assertIn("whenNotMatchedInsertAll", job)
        self.assertNotRegex(job, r"\bround\(")

    def test_registry_lists_the_stream_module(self):
        registry = json.loads((ROOT / "cloud360/platform_modules.json").read_text(encoding="utf-8"))
        module = next(row for row in registry["modules"] if row["id"] == "activity_stream")
        self.assertIn("cloud360/activity_stream_proof.py", module["code"])
        self.assertIn("pr18", module["evidence"])


if __name__ == "__main__":
    unittest.main()
