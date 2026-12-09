"""Credit metrics against their definitions, scikit-learn and the failure modes listed in TXT §5 and §20."""
import unittest

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from cloud360.credit_risk import metrics as m


def logistic_sample(n, seed, intercept=-2.0, slope=1.5):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    p = 1 / (1 + np.exp(-(intercept + slope * x)))
    return x, p, (rng.random(n) < p).astype(float)


class DiscriminationTests(unittest.TestCase):
    def test_auc_matches_sklearn_with_ties(self):
        rng = np.random.default_rng(1)
        y = (rng.random(3000) < 0.2).astype(float)
        score = np.round(rng.random(3000) + 0.3 * y, 1)  # heavy ties
        self.assertAlmostEqual(m.auc(y, score), roc_auc_score(y, score), places=12)
        self.assertAlmostEqual(m.gini(y, score), 2 * roc_auc_score(y, score) - 1, places=12)

    def test_auc_of_a_constant_score_is_half(self):
        self.assertAlmostEqual(m.auc([0, 1, 0, 1], [0.3] * 4), 0.5)

    def test_single_class_raises(self):
        for fn in (m.auc, m.ks):
            with self.assertRaises(ValueError):
                fn([0, 0, 0], [0.1, 0.2, 0.3])

    def test_labels_must_be_binary(self):
        with self.assertRaises(ValueError):
            m.auc([0, 2, 1], [0.1, 0.2, 0.3])

    def test_ks_is_invariant_to_row_order_inside_ties(self):
        y = np.array([1, 0, 1, 0, 0, 1, 0, 0], dtype=float)
        s = np.array([0.5, 0.5, 0.5, 0.5, 0.2, 0.9, 0.1, 0.2])
        base = m.ks(y, s)
        rng = np.random.default_rng(0)
        for _ in range(20):
            i = rng.permutation(len(y))
            self.assertAlmostEqual(m.ks(y[i], s[i]), base, places=12)

    def test_ks_row_by_row_would_overstate_on_ties(self):
        y = np.array([1, 1, 0, 0], dtype=float)
        s = np.array([0.5, 0.5, 0.5, 0.5])
        self.assertEqual(m.ks(y, s), 0.0)  # all tied: no separation at any threshold

    def test_average_precision_matches_sklearn(self):
        _, p, y = logistic_sample(4000, 2)
        self.assertAlmostEqual(m.average_precision(y, p), average_precision_score(y, p), places=10)


class CalibrationTests(unittest.TestCase):
    def test_well_calibrated_sample(self):
        _, p, y = logistic_sample(200_000, 3)
        line = m.calibration_line(y, p)
        self.assertAlmostEqual(line["slope"], 1.0, delta=0.03)
        self.assertAlmostEqual(line["intercept"], 0.0, delta=0.03)
        self.assertLess(m.ece(y, p)["ece"], 0.005)
        self.assertAlmostEqual(m.observed_expected(y, p), 1.0, delta=0.02)

    def test_overconfident_scores_have_slope_below_one(self):
        x, p, y = logistic_sample(100_000, 4)
        sharp = 1 / (1 + np.exp(-(-2.0 + 3.0 * x)))  # twice the true slope
        self.assertLess(m.calibration_line(y, sharp)["slope"], 0.6)
        self.assertGreater(m.ece(y, sharp)["ece"], m.ece(y, p)["ece"])

    def test_level_shift_keeps_ranking_but_breaks_calibration(self):
        x, p, y = logistic_sample(100_000, 5)
        shifted = 1 / (1 + np.exp(-(-1.0 + 1.5 * x)))  # same order, higher level
        self.assertAlmostEqual(m.auc(y, shifted), m.auc(y, p), places=12)
        self.assertGreater(m.brier(y, shifted), m.brier(y, p))
        self.assertLess(m.observed_expected(y, shifted), 0.8)

    def test_ece_reports_bins_and_n(self):
        _, p, y = logistic_sample(1000, 6)
        out = m.ece(y, p, bins=10)
        self.assertEqual(out["n"], 1000)
        self.assertEqual(sum(row["n"] for row in out["table"]), 1000)


class StabilityTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        self.ref, self.same, self.shift = rng.normal(0, 1, 50_000), rng.normal(0, 1, 50_000), rng.normal(1, 1, 50_000)

    def test_mean_shift_of_one_sd_gives_psi_near_one(self):
        value = m.psi(self.ref, self.shift)["psi"]
        self.assertGreater(value, 0.8)   # symmetric KL of N(0,1) vs N(1,1) is 1.0; 10 bins capture most
        self.assertLess(value, 1.05)
        self.assertLess(m.psi(self.ref, self.same)["psi"], 0.01)

    def test_psi_is_permutation_invariant_but_not_shift_invariant(self):
        rng = np.random.default_rng(8)
        self.assertAlmostEqual(m.psi(self.ref, self.shift)["psi"], m.psi(self.ref, rng.permutation(self.shift))["psi"])
        self.assertGreater(m.psi(self.ref, self.same + 0.5)["psi"], m.psi(self.ref, self.same)["psi"] + 0.1)

    def test_bins_come_from_reference_and_are_open_ended(self):
        edges = m.reference_edges(self.ref)
        self.assertEqual((edges[0], edges[-1]), (-np.inf, np.inf))
        out = m.psi(self.ref, self.ref + 100)  # every value beyond the last inner edge still lands in a bin
        self.assertEqual(out["n_current"], len(self.ref))
        self.assertTrue(np.isfinite(out["psi"]))

    def test_missing_bucket_and_smoothing_keep_psi_finite(self):
        cur = self.same.copy()
        cur[:5000] = np.nan
        out = m.psi(self.ref, cur)
        self.assertEqual(out["table"][-1]["bucket"], "missing")
        self.assertGreater(out["table"][-1]["cur_share"], 0.09)
        self.assertTrue(np.isfinite(out["psi"]))
        self.assertAlmostEqual(sum(r["cur_share"] for r in out["table"]), 1.0, places=12)

    def test_small_samples_are_flagged_unreliable(self):
        self.assertFalse(m.psi(self.ref, self.same[:50])["reliable"])

    def test_categorical_psi_maps_unseen_categories_to_unknown(self):
        out = m.psi_categorical(["a"] * 500 + ["b"] * 500, ["a"] * 400 + ["c"] * 600)
        self.assertAlmostEqual(out["unknown_share"], 0.6)
        self.assertGreater(out["psi"], 0.25)


class WoeTests(unittest.TestCase):
    def test_woe_sign_convention_and_iv(self):
        x, _, y = logistic_sample(20_000, 9)
        fit = m.woe_iv(x, y, bins=6)
        woe = [row["woe"] for row in fit["table"][:-1]]
        self.assertGreater(woe[0], 0)            # low x = low risk = more goods = positive WoE
        self.assertLess(woe[-1], 0)
        self.assertTrue(all(a > b for a, b in zip(woe, woe[1:])))
        self.assertGreater(fit["iv"], 0.1)

    def test_single_class_raises(self):
        with self.assertRaises(ValueError):
            m.woe_iv([1.0, 2.0, 3.0], [0, 0, 0])

    def test_transform_reuses_train_bins_and_missing_bucket(self):
        x, _, y = logistic_sample(5000, 10)
        x[:100] = np.nan
        fit = m.woe_iv(x, y)
        out = m.woe_transform(np.array([np.nan, -10.0, 10.0]), fit)
        self.assertEqual(out[0], fit["table"][-1]["woe"])
        self.assertEqual(out[1], fit["table"][0]["woe"])
        self.assertEqual(out[2], fit["table"][-2]["woe"])


class HorizonAndBootstrapTests(unittest.TestCase):
    def test_monthly_pd_is_not_multiplied_by_twelve(self):
        p = 0.12
        annual = m.hazard_to_horizon(p, 12)
        self.assertAlmostEqual(annual, 1 - 0.88 ** 12)
        self.assertLess(annual, p * 12)
        self.assertLess(m.hazard_to_horizon(0.2, 12), 1.0)  # 0.2 x 12 = 2.4 is not a probability

    def test_paired_bootstrap_of_identical_models_is_zero(self):
        _, p, y = logistic_sample(2000, 11)
        out = m.paired_bootstrap(y, p, p, n=200)
        self.assertEqual(out["delta"], 0.0)
        self.assertEqual(out["ci95"], [0.0, 0.0])

    def test_confusion_counts_add_up(self):
        _, p, y = logistic_sample(1000, 12)
        c = m.confusion(y, p, 0.2)
        self.assertEqual(c["tp"] + c["fp"] + c["fn"] + c["tn"], 1000)


if __name__ == "__main__":
    unittest.main()
