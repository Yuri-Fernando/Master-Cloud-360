import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloud360 import mlops_registry as m
from cloud360.serverless import scoring_core


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.signer = m.Signer()
        self.registry = m.Registry(self.folder.name, trusted=[self.signer])
        self.holdout = m.synthetic(600, 7)

    def tearDown(self):
        self.folder.cleanup()

    def promote(self, version, coefficients):
        self.registry.register(m.package(self.signer, version, coefficients))
        decision = self.registry.gate(version, self.holdout)
        self.registry.promote(decision)
        return decision

    def assert_refused(self, reason, pkg):
        with self.assertRaises(m.Rejected) as caught:
            self.registry.register(pkg)
        self.assertEqual(caught.exception.reason, reason)

    def test_registry_serving_is_bit_identical_to_scoring_core(self):
        self.promote("1.0.0", dict(scoring_core.COEFFICIENTS))
        version, scores = self.registry.serve(m.GOLDEN)
        self.assertEqual(version, "1.0.0")
        self.assertEqual(scores, [scoring_core.score(row) for row in m.GOLDEN])

    def test_every_invalid_package_has_its_own_reason(self):
        coefficients = dict(scoring_core.COEFFICIENTS)
        tampered = m.package(self.signer, "1.0.0", coefficients)
        tampered["artifact"] = tampered["artifact"].replace(b"-2.2", b"-1.2")
        self.assert_refused("artifact_hash_mismatch", tampered)
        forged = m.package(self.signer, "1.0.0", coefficients)
        forged["manifest"]["version"] = "9.9.9"
        self.assert_refused("invalid_signature", forged)
        self.assert_refused("untrusted_signer", m.package(m.Signer(), "1.0.0", coefficients))
        self.assert_refused("out_of_scope_model",
                            m.package(self.signer, "1.0.0", coefficients, model="riskcredit-champion"))
        self.assert_refused("incompatible_features",
                            m.package(self.signer, "1.0.0", coefficients, features=m.FEATURES[1:]))
        self.assert_refused("parity_regression",
                            m.package(self.signer, "1.0.0", coefficients, golden_from=m.TRUTH))
        self.assert_refused("invalid_version", m.package(self.signer, "v1", coefficients))
        self.assertEqual(self.registry.versions(), [])
        events = [entry["event"] for entry in self.registry._entries()]
        self.assertEqual(events, ["rejected"] * 7)

    def test_gate_blocks_regression_and_rollback_restores_previous(self):
        self.promote("1.0.0", dict(scoring_core.COEFFICIENTS))
        self.promote("1.1.0", dict(m.TRUTH))
        self.assertEqual(self.registry.champion(), "1.1.0")
        worse = {**m.TRUTH, "utilization": -m.TRUTH["utilization"]}
        self.registry.register(m.package(self.signer, "1.2.0", worse))
        decision = self.registry.gate("1.2.0", self.holdout)
        self.assertIn("auc_regression", decision["reasons"])
        with self.assertRaises(m.Rejected):
            self.registry.promote(decision)
        self.assertEqual(self.registry.champion(), "1.1.0")
        self.assertEqual(self.registry.rollback("test"), "1.0.0")
        self.assertEqual(self.registry.serve(m.GOLDEN)[0], "1.0.0")
        self.assert_refused("version_not_newer", m.package(self.signer, "1.1.0", dict(m.TRUTH)))

    def test_audit_chain_detects_edits(self):
        self.promote("1.0.0", dict(scoring_core.COEFFICIENTS))
        self.assertEqual(self.registry.verify_chain(), 3)
        path = Path(self.registry.audit_path)
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        rows[1]["detail"]["passed"] = False
        path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
        with self.assertRaises(m.Rejected) as caught:
            self.registry.verify_chain()
        self.assertEqual(caught.exception.reason, "audit_chain_broken")


class StatisticsTests(unittest.TestCase):
    def test_fit_recovers_the_synthetic_truth_closely(self):
        fitted = m.fit(m.synthetic(3000, 11))
        for term in ("debt_ratio", "utilization", "delinquencies"):
            self.assertAlmostEqual(fitted[term], m.TRUTH[term], delta=0.5)

    def test_auc_handles_ties_and_order(self):
        self.assertEqual(m.auc([0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]), 0.75)
        self.assertEqual(m.auc([0.5, 0.5], [0, 1]), 0.5)
        with self.assertRaises(ValueError):
            m.auc([0.2, 0.3], [1, 1])

    def test_psi_is_low_for_same_distribution_and_high_after_shift(self):
        reference = m.synthetic(2000, 1)
        self.assertEqual(m.drift_report(reference, m.synthetic(2000, 2))["status"], "OK")
        shifted = m.synthetic(2000, 3, shift={"debt_ratio": lambda v: v * 2 + 0.5})
        report = m.drift_report(reference, shifted)
        self.assertEqual(report["features"]["debt_ratio"]["status"], "ALERT")
        self.assertEqual(report["features"]["income_k"]["status"], "OK")

    def test_canary_bucket_is_deterministic(self):
        self.assertEqual([m.canary_bucket(f"id-{n}", 10) for n in range(50)],
                         [m.canary_bucket(f"id-{n}", 10) for n in range(50)])
        self.assertFalse(any(m.canary_bucket(f"id-{n}", 0) for n in range(50)))


if __name__ == "__main__":
    unittest.main()
