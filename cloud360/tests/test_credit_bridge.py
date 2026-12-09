"""Gold -> Credit Lab bridge on a Gold-shaped table built from the source oracle (Spark itself is proven by de_proof)."""
from pathlib import Path
import tempfile
import unittest

from cloud360.data_engineering import credit_bridge, sources


class CreditBridgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        frame = sources.truth(2, 800, seed=7)
        (root / "gold").mkdir()
        frame.assign(customer_id=frame["customer"])[credit_bridge.GOLD_COLUMNS].to_parquet(root / "gold" / "part-0.parquet")
        sources.outcomes(frame).to_csv(root / "outcomes.csv", index=False)
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_contract_rejects_missing_column(self):
        import pandas as pd
        bad = self.root / "bad"
        bad.mkdir(exist_ok=True)
        pd.read_parquet(self.root / "gold").drop(columns=["utilization"]).to_parquet(bad / "part-0.parquet")
        with self.assertRaisesRegex(ValueError, "missing columns"):
            credit_bridge.load_gold(bad, self.root / "outcomes.csv")

    def test_full_flow_controls_hold(self):
        result = credit_bridge.run(self.root / "gold", self.root / "outcomes.csv")
        pin_missing = "SourceError" in str(result["riskcredit"].get("error", ""))
        failed = [k for k, v in result["checks"].items()
                  if not v and not (pin_missing and k == "riskcredit_refused_and_pending")]
        self.assertEqual(failed, [], result.get("governance"))
        self.assertLess(result["shap"]["additivity_max_error"], 1e-9)
        if pin_missing:  # every other control was asserted above; the RiskCredit refusal needs the pinned clone
            self.skipTest(f"RiskCredit pin unavailable: {result['riskcredit']['error']}")
        self.assertEqual(result["riskcredit"]["approval_status_after"], "PendingManualApproval")


if __name__ == "__main__":
    unittest.main()
