"""Azure & Databricks Engineering Lab: host-side pieces (no Docker needed).

Spark jobs themselves run in the isolated container and are proven by ``de_proof``; here we test the source
decomposition (features recomposable), REST ingestion resilience/idempotency and CDC event semantics.
"""
import json
from pathlib import Path
import random
import tempfile
import unittest

import pandas as pd

from cloud360.data_engineering import rest_ingest as ri
from cloud360.data_engineering import sources


class SourcesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = sources.truth(2, 300, seed=11)

    def test_customers_are_unique_even_when_the_cohort_generator_collides(self):
        # regression: at 100k rows the cohort generator yields ~7 colliding customer ids, which made the
        # per-request oracle disagree with the (correct) customer-level point-in-time Gold.
        self.assertTrue(sources.truth(2, 300, seed=11)["customer"].is_unique)
        big = sources.truth(4, 25_000, seed=360)
        self.assertTrue(big["customer"].is_unique)
        self.assertGreater(big.attrs["customer_collisions_reassigned"], 0)

    def test_application_amounts_recompose_features(self):
        stream, stats = sources.applications(self.frame, seed=11)
        invalid = set(stats["invalid_request_ids"])
        by_id = {}
        for rec in stream:
            by_id.setdefault(rec["request_id"], rec)
        self.assertEqual(len(stream), stats["applications"] + stats["duplicates_injected"])
        for row in self.frame.itertuples(index=False):
            if row.request_id in invalid:
                continue
            rec = by_id[row.request_id]
            income = rec["applicant"]["income"]["monthly_brl"]
            # amounts are rounded to cents: |err income_k| <= 0.005*12/1000 = 6e-5 (analytic bound)
            self.assertLessEqual(abs(income * 12 / 1000 - row.income_k), 6e-5 + 1e-12)
            self.assertLess(abs(rec["liabilities"]["monthly_debt_brl"] / income - row.debt_ratio), 1e-5)

    def test_last_statement_before_application_is_the_feature_and_trap_is_after(self):
        st = sources.statements(self.frame, seed=11)
        merged = st.merge(self.frame[["customer", "applied_at", "utilization"]], left_on="customer_id", right_on="customer")
        before = merged[merged["statement_ts"] < merged["applied_at"]]
        last = before.sort_values("statement_ts").groupby("customer_id").tail(1)
        err = (last["balance_brl"] / last["limit_brl"] - last["utilization"]).abs().max()
        self.assertLess(err, 1e-9)
        self.assertEqual(int((merged["statement_ts"] >= merged["applied_at"]).sum()), len(self.frame))  # one trap each

    def test_cdc_final_state_reproduces_delinquencies(self):
        ev, stats = sources.payment_events(self.frame, seed=11)
        self.assertGreater(stats["out_of_order_inserts"], 0)
        final = ev.drop_duplicates(["payment_id", "seq"]).sort_values("seq").groupby("payment_id").tail(1)
        final = final[final["op"] != "D"].merge(self.frame[["customer", "applied_at", "delinquencies"]], left_on="customer_id", right_on="customer")
        window = (final["due_ts"] < final["applied_at"]) & (final["due_ts"] >= final["applied_at"] - pd.Timedelta(days=730))
        counts = final[window & (final["dpd"] >= 30)].groupby("customer").size()
        expected = self.frame.set_index("customer")["delinquencies"]
        got = counts.reindex(expected.index, fill_value=0)
        self.assertTrue((got.values == expected.values).all())

    def test_schema_drift_turns_amounts_into_strings_and_adds_channel(self):
        stream, _ = sources.applications(self.frame, seed=11)
        pages = sources.pages(stream, 100, drift_from_page=2)
        self.assertNotIn("channel", pages[0][0])
        self.assertIn("channel", pages[2][0])
        self.assertIsInstance(pages[2][0]["liabilities"]["monthly_debt_brl"], str)


class RestIngestTest(unittest.TestCase):
    def test_retries_idempotency_and_resume(self):
        pages = [[{"request_id": f"r{p}-{i}"} for i in range(3)] for p in range(8)]
        with tempfile.TemporaryDirectory() as tmp, ri.MockApi(pages, retry_after_s=0.05) as api:
            landing = Path(tmp) / "landing"
            first = ri.ingest(api.url, landing)
            self.assertTrue(first["complete"])
            self.assertEqual(first["status_counts"].get("429"), 1)
            self.assertEqual(first["status_counts"].get("500"), 1)
            self.assertEqual(first["repeated_cursor"], 1)
            self.assertEqual(first["pages_skipped_idempotent"], 1)  # stuck cursor re-served identical page
            self.assertEqual(first["records_landed"], 24)
            again = ri.ingest(api.url, landing)
            self.assertEqual(again["pages_written"], 0)
            (landing / "_checkpoint.json").unlink()  # lost checkpoint: content hash still prevents duplicates
            replay = ri.ingest(api.url, landing)
            self.assertEqual(replay["pages_written"], 0)
            self.assertEqual(len(list(landing.glob("page_*.json"))), 8)

    def test_backoff_honours_retry_after_and_cap(self):
        rng = random.Random(1)
        self.assertGreaterEqual(ri.backoff_delay(0, rng, retry_after=1.5), 1.5)
        self.assertLessEqual(max(ri.backoff_delay(10, rng) for _ in range(50)), 2.0)

    def test_non_retryable_status_fails_fast(self):
        with tempfile.TemporaryDirectory() as tmp, ri.MockApi([], fault_429=-1, fault_500=-1, stuck_page=-1) as api:
            with self.assertRaisesRegex(RuntimeError, "HTTP 404 after 1 attempts"):
                ri.ingest(api.url, Path(tmp) / "landing")
            self.assertEqual(len(api.log), 1)  # 404 is not retried


class NoSqlPartitionKeyTest(unittest.TestCase):
    def test_hot_tenant_is_flagged_and_hierarchical_key_recommended(self):
        from cloud360.data_engineering import nosql

        facts = {"docs": 1000, "avg_doc_bytes": 400, "customers": 300,
                 "by_tenant": [{"tenant_id": "t00", "n": 350}, {"tenant_id": "t01", "n": 13}],
                 "by_customer_top": [{"customer_id": "t00-c1", "n": 9}]}
        out = nosql.partition_key_analysis(facts)
        self.assertEqual(out["recommended"], "tenant_id+customer_id (hierarchical)")
        self.assertAlmostEqual(out["candidates"]["tenant_id"]["largest_share"], 0.35)
        self.assertNotIn("AP3", out["candidates"]["customer_id"]["single_partition"])
        self.assertEqual(out["candidates"]["id"]["single_partition"], ["AP1"])
        self.assertEqual(out["hot_tenant_projected_bytes_at_this_scale"], 350 * 400)


if __name__ == "__main__":
    unittest.main()
