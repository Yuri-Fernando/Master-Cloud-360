import copy
from pathlib import Path
import unittest

from cloud360 import finops

ROOT = Path(__file__).resolve().parents[2]
USAGE = {"load": {"seconds": 30, "requests_by_tenant": {"tenant-a": 900, "tenant-b": 2700},
                  "cpu_seconds_by_replica": {"r1": 3.0, "r2": 3.0, "r3": 3.0},
                  "peak_rss_mb_by_replica": {"r1": 40.0, "r2": 42.0, "r3": 41.0}, "billed_ms": 2.4},
         "idle": {"seconds": 20, "cpu_seconds_by_replica": {"r1": 0.1, "r2": 0.1, "r3": 0.1}}}


class RatecardTests(unittest.TestCase):
    def test_ratecard_is_hypothetical_with_official_sources(self):
        card = finops.load_ratecard()
        self.assertEqual(card["status"], "HYPOTHETICAL_PUBLIC_LIST_PRICE")
        for name in finops.REQUIRED_ITEMS:
            self.assertTrue(card["items"][name]["source_url"].startswith("https://aws.amazon.com/"))

    def test_unlabelled_or_unsourced_ratecard_is_refused(self):
        card = finops.load_ratecard()
        for broken in ({**card, "status": "ACTUAL"},
                       {**card, "items": {**card["items"], "lambda_request": {"unit_price": 1, "source_url": ""}}},
                       {**card, "items": {**card["items"], "fargate_gb_hour": {"unit_price": 0,
                                                                               "source_url": "https://aws.amazon.com/x"}}}):
            with self.subTest(broken=str(broken)[:60]), self.assertRaises(ValueError):
                finops.validate_ratecard(broken)


class EstimateTests(unittest.TestCase):
    def setUp(self):
        self.card = finops.load_ratecard()
        self.report = finops.estimate(self.card, copy.deepcopy(USAGE))

    def test_known_arithmetic(self):
        lam = finops.lambda_month(self.card, 1_000_000, 2.4, 128)  # 3 ms billed, 128 MB
        self.assertAlmostEqual(lam["quantities"]["lambda_gb_second"], 375.0)
        self.assertAlmostEqual(lam["cost"], 0.2 + 375 * 0.0000166667, places=6)
        far = finops.fargate_month(self.card, 1, 1.0, 2.0)
        self.assertAlmostEqual(far["cost"], 730 * (0.04048 + 2 * 0.004445), places=6)
        self.assertEqual(finops.lambda_memory_mb(40), 128)
        self.assertEqual(finops.lambda_memory_mb(200), 256)

    def test_right_sizing_respects_utilisation_memory_and_minimum(self):
        sized = finops.right_size(self.card, cores=0.3, peak_rss_mb=42)
        self.assertGreaterEqual(sized["tasks"], finops.MIN_TASKS)
        self.assertLessEqual(0.3 / (sized["tasks"] * sized["vcpu"]), finops.TARGET_UTILISATION)
        self.assertGreaterEqual(sized["gb"], 42 * finops.MEMORY_HEADROOM / 1024)
        heavy = finops.right_size(self.card, cores=3.0, peak_rss_mb=1500)
        self.assertGreaterEqual(heavy["tasks"] * heavy["vcpu"] * finops.TARGET_UTILISATION, 3.0)
        self.assertGreaterEqual(heavy["gb"], 1500 * 1.25 / 1024)

    def test_report_separates_billed_from_hypothetical_and_allocates_tenants(self):
        arch = self.report["architectures"]
        self.assertLessEqual(arch["fargate_right_sized"]["cost"], arch["fargate_baseline"]["cost"])
        self.assertEqual(self.report["measured"]["rps"], 120.0)
        self.assertEqual(self.report["tenants"]["tenant-b"]["share"], 0.75)
        for name in arch:
            self.assertAlmostEqual(sum(t[name] for t in self.report["tenants"].values()), arch[name]["cost"], places=2)
        rows = finops.focus_rows(self.card, self.report, "2026-12-01T00:00:00+00:00", "projection")
        self.assertTrue(rows and all(r["BilledCost"] == 0 and r["ListCost"] > 0 for r in rows))
        self.assertEqual({r["Tags"]["architecture"] for r in rows}, set(arch))

    def test_breakeven_is_where_lambda_matches_always_on(self):
        rps = self.report["breakeven_rps_vs_right_sized"]
        lam = finops.lambda_month(self.card, rps * finops.SECONDS_PER_MONTH, 2.4, 128)["cost"]
        self.assertAlmostEqual(lam, self.report["architectures"]["fargate_right_sized"]["cost"], delta=0.05)

    def test_model_has_no_network_or_cloud_sdk(self):
        source = (ROOT / "cloud360/finops.py").read_text(encoding="utf-8")
        for token in ("import boto3", "botocore", "urllib", "http.client", "import socket", "import requests"):
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main()
