"""P0 audit of the RiskCredit champion: findings are read from the pin; the temporal design runs on synthetic data."""
import unittest

from cloud360.credit_risk import riskcredit as rc
from cloud360.credit_risk import riskcredit_p0 as p0


class TemporalDesignTest(unittest.TestCase):
    def test_embargo_design_and_calibration_gap(self):
        out = p0.temporal_validation_synthetic(seed=11, rows=800)
        self.assertIn("embargo 6-17", out["design"])
        self.assertGreater(out["random_split_model_on_oot"]["o_e"] - out["random_split_on_months_0_17"]["o_e"], 0.15)


class PinnedFindingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.champion = rc.Champion()
        except rc.SourceError as exc:
            raise unittest.SkipTest(f"RiskCredit pin unavailable: {exc}")

    def test_horizon_inconsistency_is_reported(self):
        out = p0.horizon_audit(self.champion)
        self.assertTrue(out["inconsistent"])
        self.assertTrue(out["economics_block_claims_12_months"])

    def test_served_bytes_are_bound_to_card_only_through_the_tarball(self):
        out = p0.artifact_hash_audit(self.champion)
        self.assertEqual(out["card_artifact_sha256_matches"], ["model.tar.gz"])
        self.assertTrue(out["served_bound_to_card_via_tar"])
        self.assertFalse(out["card_lists_served_artifact_hash"])
        self.assertEqual(self.champion.approval_status, "PendingManualApproval")


if __name__ == "__main__":
    unittest.main()
