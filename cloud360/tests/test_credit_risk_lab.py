"""Credit Risk Lifecycle Lab: adapter, governance, monitoring, serving events, SHAP additivity, determinism.

Tests that need the pinned RiskCredit / Credit Score worktrees skip (with the reason) when they are absent.
"""
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from cloud360 import mlops_registry as reg
from cloud360.credit_risk import governance as gov
from cloud360.credit_risk import monitoring as mon
from cloud360.credit_risk import serving
from cloud360.credit_risk import synthetic as syn
from contracts.validate import validate

try:
    from cloud360.credit_risk import riskcredit as rc
    rc.Pinned("riskcredit"), rc.Pinned("creditscore")
    PINNED = None
except Exception as error:  # worktree or pinned commit absent on this machine
    PINNED = f"pinned worktrees unavailable: {error}"

TODAY = date(2027, 1, 15)
REASON = "independent lab review of the holdout gate and calibration"


def governed(tmp: Path, review_days: int = 180):
    signer = reg.Signer()
    g = gov.Governed(tmp / "registry", signer, review_days)
    holdout = list(zip(syn.records(syn.history(range(6, 8), 600, 7)), syn.history(range(6, 8), 600, 7)[syn.TARGET].tolist()))
    return g, signer, holdout


class Synthetic(unittest.TestCase):
    def test_same_seed_same_fingerprint(self):
        a, b = syn.history(range(0, 3), 300, 11), syn.history(range(0, 3), 300, 11)
        self.assertEqual(syn.fingerprint(a), syn.fingerprint(b))
        self.assertNotEqual(syn.fingerprint(a), syn.fingerprint(syn.history(range(0, 3), 300, 12)))

    def test_labels_never_zero_before_maturity(self):
        frame = syn.history(range(0, 6), 400, 3)
        status = syn.labels_as_of(frame, as_of=5)  # every window still open (maturity = month + 12)
        self.assertFalse((status == "MATURED").any())
        early = status == "DEFAULTED_EARLY"
        self.assertTrue((frame.loc[early, syn.TARGET] == 1).all())
        self.assertEqual(set(status.unique()) - {"DEFAULTED_EARLY", "UNKNOWN"}, set())


class Governance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_segregation_reason_and_approval_required(self):
        g, _, holdout = governed(self.root)
        v = g.register("1.0.0", dict(syn.scoring_core.COEFFICIENTS), {"source": "test"})
        with self.assertRaises(reg.Rejected) as ctx:
            g.promote(g.registry.gate(v, holdout), TODAY)
        self.assertEqual(ctx.exception.reason, "no_human_approval")
        with self.assertRaises(reg.Rejected) as ctx:
            g.approve(v, gov.LAB_OWNER, TODAY, REASON)
        self.assertEqual(ctx.exception.reason, "segregation_of_duties")
        with self.assertRaises(reg.Rejected) as ctx:
            g.approve(v, gov.LAB_APPROVER, TODAY, "ok")
        self.assertEqual(ctx.exception.reason, "approval_reason_required")
        g.approve(v, gov.LAB_APPROVER, TODAY, REASON)
        self.assertIsNone(g.promote(g.registry.gate(v, holdout), TODAY))  # returns the previous champion
        self.assertEqual(g.registry.champion(), v)

    def test_overdue_review_blocks_promotion_not_rollback(self):
        g, _, holdout = governed(self.root, review_days=30)
        v1 = g.register("1.0.0", dict(syn.scoring_core.COEFFICIENTS), {"source": "test"})
        g.approve(v1, gov.LAB_APPROVER, TODAY, REASON)
        g.promote(g.registry.gate(v1, holdout), TODAY)
        coef = dict(syn.scoring_core.COEFFICIENTS, intercept=syn.scoring_core.COEFFICIENTS["intercept"] - 0.05)
        v2 = g.register("1.1.0", coef, {"source": "test"})
        g.approve(v2, gov.LAB_APPROVER, TODAY, REASON)
        decision = g.registry.gate(v2, holdout)
        if not decision["passed"]:
            self.skipTest(f"synthetic challenger did not pass the technical gate: {decision.get('reasons')}")
        with self.assertRaises(reg.Rejected) as ctx:
            g.promote(decision, TODAY + timedelta(days=31))
        self.assertEqual(ctx.exception.reason, "review_overdue")
        g.promote(decision, TODAY + timedelta(days=10))
        self.assertEqual(g.rollback("incident drill", TODAY + timedelta(days=400)), v1)
        events = [e["event"] for e in g.registry._entries()]
        self.assertIn("promotion_refused", events)
        self.assertEqual(events[-1], "rolled_back")


class Monitoring(unittest.TestCase):
    def setUp(self):
        self.policy = mon.load_policy()
        self.reference = syn.history(range(0, 3), 1500, 21)

    def test_open_window_is_not_yet_matured_and_matches_contract(self):
        current = syn.history(range(20, 22), 1500, 22)
        w = mon.window(self.reference, current, as_of=25, policy=self.policy)
        self.assertEqual(w["performance"]["status"], "NOT_YET_MATURED")
        self.assertNotIn("metrics", w["performance"])
        self.assertEqual(validate("credit_monitoring_window.v1", json.loads(json.dumps(w, default=float))), [])

    def test_matured_window_reports_metrics(self):
        current = syn.history(range(3, 5), 1500, 23)
        w = mon.window(self.reference, current, as_of=40, policy=self.policy)
        self.assertIn(w["performance"]["status"], ("OK", "ALERT"))
        self.assertTrue(0.5 < w["performance"]["metrics"]["auc"] < 1.0)

    def test_every_policy_section_is_read_by_code(self):
        source = Path(mon.__file__).read_text(encoding="utf-8")
        for section in ("data_quality", "stability", "performance", "governance"):
            for key, value in self.policy[section].items():
                if section == "governance" and key == "review_interval_days":
                    continue  # read by scenarios.Lab when building Governed
                if isinstance(value, dict):
                    continue  # action catalogue, read through actions[...]
                self.assertIn(f'"{key}"', source, f"{section}.{key} is declared but unused")


class Serving(unittest.TestCase):
    def test_events_carry_no_features_and_validate(self):
        with tempfile.TemporaryDirectory() as folder:
            g, _, holdout = governed(Path(folder))
            v = g.register("1.0.0", dict(syn.scoring_core.COEFFICIENTS), {"source": "test"})
            g.approve(v, gov.LAB_APPROVER, TODAY, REASON)
            g.promote(g.registry.gate(v, holdout), TODAY)
            frame = syn.cohort(30, 40, 5)
            events, pds = serving.serve_month(g, frame, 30, 0.25)
        self.assertEqual(len(events), 40)
        self.assertFalse(np.isnan(pds).any())
        for event in events:
            self.assertEqual(validate("credit_prediction_event.v1", event), [])
            line = serving.log_line(event)
            for feature in syn.FEATURES:
                self.assertNotIn(f'"{feature}"', line)
            self.assertEqual(event["pd_horizon_months"], 12)

    def test_outcome_events_unknown_label_is_null(self):
        frame = syn.cohort(10, 60, 9)
        events = serving.outcome_events(frame, as_of=12)
        for event in events:
            self.assertEqual(validate("credit_outcome_event.v1", event), [])
            if event["status"] == "UNKNOWN":
                self.assertIsNone(event["label"])


class Notebooks(unittest.TestCase):
    def test_ten_notebooks_label_their_outputs_and_load_no_secrets(self):
        from cloud360.credit_risk import notebooks
        expected = ["01_problem_data_target", "02_woe_iv_scorecard", "03_model_evaluation_and_calibration",
                    "04_shap_local_global", "05_drift_and_label_maturity", "06_financial_impact_and_ecl",
                    "07_registry_serving_parity", "08_production_incident_case", "09_challenger_rollback"]
        self.assertEqual(list(notebooks.NOTEBOOKS), expected)
        self.assertEqual(notebooks.PRIVATE_OUT.relative_to(notebooks.ROOT).parts[:2], ("docs", "private"))
        for name, cells in {**notebooks.NOTEBOOKS, **notebooks.PRIVATE_NOTEBOOKS}.items():
            self.assertEqual(cells[0][0], "md", name)
            self.assertIn("**Tipo de saída:**", cells[0][1], name)
            source = "\n".join(src for _, src in cells)
            for forbidden in (".env", "os.environ", "_private", "requests.", "urllib", "boto3"):
                self.assertNotIn(forbidden, source, f"{name}: {forbidden}")


class PlatformView(unittest.TestCase):
    def test_view_is_bounded_and_keeps_objects_apart(self):
        from cloud360 import platform
        view = platform.credit_risk_view()
        if view["state"] != "HISTORICAL_EVIDENCE":
            self.skipTest(f"no local credit risk evidence: {view['state']}")
        text = json.dumps(view, ensure_ascii=False)
        for forbidden in ("_private/", ":\\\\", "dduas", "request_id"):
            self.assertNotIn(forbidden, text.lower())
        self.assertEqual(view["champion"]["approval_status"], "PendingManualApproval")
        self.assertEqual(view["champion"]["scope"], "OFFLINE_EVALUATION_ONLY")
        self.assertEqual(len(view["scenarios"]), 14)
        self.assertLess(len(text), 64 * 1024)

    def test_dashboard_section_ids_exist(self):
        import re
        web = Path(__file__).resolve().parents[1] / "web"
        script, page = (web / "app.js").read_text(encoding="utf-8"), (web / "index.html").read_text(encoding="utf-8")
        used = set(re.findall(r'"(credito-[a-z]+)"', script))
        self.assertTrue({"credito-status", "credito-rows", "credito-windows", "credito-facts", "credito-content"} <= used)
        for element_id in used:
            self.assertIn(f'id="{element_id}"', page)
        self.assertIn('href="#credito"', page)
        self.assertIn('api("credit-risk")', script)


@unittest.skipIf(PINNED, PINNED or "")
class RiskCreditAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.champion = rc.Champion()

    def test_golden_parity_and_approval_untouched(self):
        parity = self.champion.golden_parity()
        self.assertTrue(parity["passed"])
        self.assertEqual(self.champion.approval_status, "PendingManualApproval")

    def test_refuses_when_served_bytes_differ(self):
        class Tampered(rc.Pinned):
            def read(self, path):
                data = super().read(path)
                return data + b" " if path.endswith("xgboost-model.json") else data
        with self.assertRaises(rc.SourceError):
            rc.Champion(consumer=Tampered("creditscore"))

    def test_lab_registry_refuses_the_public_champion(self):
        with tempfile.TemporaryDirectory() as folder:
            out = gov.riskcredit_refusal(self.champion, reg.Signer(), Path(folder))
        self.assertEqual(out["refused_reason"], "out_of_scope_model")
        self.assertEqual(out["approval_status_after"], "PendingManualApproval")
        self.assertEqual(out["registered_versions"], [])

    def test_model_manifests_match_contract_and_keep_champion_pending(self):
        from cloud360.credit_risk import scenarios
        with tempfile.TemporaryDirectory() as folder:
            lab = scenarios.Lab(Path(folder))
            lab.setup_registry()
            manifests = scenarios.model_manifests(lab)
        for manifest in manifests:
            self.assertEqual(validate("credit_model_manifest.v1", manifest), [], manifest["model_id"])
        champion = manifests[0]
        self.assertEqual((champion["approval_status"], champion["risk_tier"], champion["horizon_months"]),
                         ("PendingManualApproval", "HIGH", 1))
        self.assertTrue(all(m["horizon_months"] == 12 for m in manifests[1:]))

    def test_shap_additivity_and_feature_order(self):
        from cloud360.credit_risk import explain
        raw, _ = rc.dataset(self.champion.producer, self.champion.card)
        sample = raw.sample(n=40, random_state=0)
        out = explain.Explainer(self.champion, raw.sample(n=300, random_state=1), size=50).explain(sample)
        self.assertLess(out["additivity_max_abs_error"], 1e-4)
        self.assertEqual(out["phi"].shape, (40, len(self.champion.features)))
        np.testing.assert_allclose(out["pd"], self.champion.predict_pd(sample), atol=1e-6)


if __name__ == "__main__":
    unittest.main()
