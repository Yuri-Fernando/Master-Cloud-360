import random
import unittest

from cloud360.aiops import detectors, engine, evaluation, forecast, rca
from cloud360.aiops.remediation import Remediator, verify_chain


def flat_with_spike(length=80, at=60, height=10.0):
    return [1.0 + 0.01 * (index % 5) for index in range(length - 20)] + \
        [1.0] * (at - (length - 20)) + [height] * (length - at)


class DetectorTests(unittest.TestCase):
    def test_detectors_flag_shift_without_lookahead(self):
        values = flat_with_spike()
        for name in ("ewma", "zscore", "mad", "moving_average", "dynamic_threshold"):
            flags = getattr(detectors, name)(values)
            self.assertEqual(len(flags), len(values))
            self.assertTrue(flags[60], name)
            self.assertFalse(any(flags[:60]), name)
        self.assertTrue(any(detectors.page_hinkley(values, threshold=2.0)[60:]))
        self.assertEqual(detectors.static_threshold([1, 5], 2), [False, True])

    def test_adwin_flags_a_persistent_upward_shift_and_stays_quiet_on_noise(self):
        rng = random.Random(3)
        flat = [1 + rng.gauss(0, 0.05) for _ in range(400)]
        shifted = flat[:200] + [value + 0.5 for value in flat[200:]]
        self.assertFalse(any(detectors.adwin(flat)))
        flags = detectors.adwin(shifted)
        self.assertFalse(any(flags[:200]))
        self.assertTrue(any(flags[200:260]))
        self.assertEqual(detectors.adwin(shifted[:230]), flags[:230])
        self.assertFalse(any(detectors.adwin([value - 0.5 if i >= 200 else value for i, value in enumerate(flat)])))
        with self.assertRaises(ValueError):
            detectors.Adwin(delta=0)

    def test_drift_series_are_reproducible(self):
        from cloud360.aiops import drift_proof
        self.assertEqual(drift_proof.series("ramp", 4), drift_proof.series("ramp", 4))
        self.assertNotEqual(drift_proof.series("ramp", 4), drift_proof.series("ramp", 5))

    def test_prefix_results_do_not_change_when_future_is_appended(self):
        values = flat_with_spike()
        self.assertEqual(detectors.mad(values[:61]), detectors.mad(values)[:61])


class ForecastTests(unittest.TestCase):
    def test_models_metrics_and_threshold(self):
        series = [0.3 + 0.01 * t for t in range(120)]
        self.assertAlmostEqual(forecast.linear_trend(series, 1)[0], 0.3 + 0.01 * 120, places=6)
        result = forecast.walk_forward(series, "linear_trend", horizon=3, season=24)
        self.assertLess(result["mase"], 0.01)
        compared = forecast.compare(series, horizon=3, season=24)
        self.assertTrue(compared["beats_naive"])
        crossing = forecast.time_to_threshold(series, 1.595, horizon=20)
        self.assertEqual(crossing["steps_point"], 11)
        self.assertEqual(forecast.replicas_needed([70, 140], 50, headroom=0.3)["replicas"], 4)
        with self.assertRaises(ValueError):
            forecast.replicas_needed([1], 0)


class RcaTests(unittest.TestCase):
    graph = {"gateway": ["api"], "api": ["db", "cache"], "db": [], "cache": []}

    def test_upstream_dependency_with_change_ranks_first(self):
        onsets = {"gateway": 110, "api": 105, "db": 100}
        changes = [{"service": "db", "at": 60, "kind": "deployment"}]
        result = rca.rank(self.graph, onsets, changes)
        self.assertEqual(result["hypotheses"][0]["service"], "db")
        self.assertTrue(rca.top_k_hit(result, "db", 1))
        self.assertIn("not proof of causation", result["caveat"])
        self.assertIn("no saturation (USE) metrics supplied", result["missing"])

    def test_empty_onsets(self):
        self.assertEqual(rca.rank(self.graph, {})["hypotheses"], [])


class RemediationTests(unittest.TestCase):
    incident = {"id": "inc-1", "confidence": 0.9}

    def test_modes_policy_and_audit_chain(self):
        calls = []
        executors = {"clear_fault_injection": lambda target: calls.append(target) or {"ok": True}}
        proposal = {"action": "clear_fault_injection", "target": "credit-workload", "params": {}}
        self.assertEqual(Remediator().apply(proposal, self.incident)["outcome"], "recommended")
        self.assertEqual(Remediator("dry_run").apply(proposal, self.incident)["outcome"], "dry_run_ok")
        approved = Remediator("approved", executors)
        self.assertEqual(approved.apply(proposal, self.incident)["outcome"], "awaiting_approval")
        self.assertEqual(approved.apply(proposal, self.incident, "operator")["outcome"], "executed")
        self.assertEqual(approved.apply(proposal, self.incident, "operator")["outcome"], "duplicate_ignored")
        self.assertEqual(calls, ["credit-workload"])
        self.assertTrue(verify_chain(approved.audit))
        approved.audit[1]["outcome"] = "tampered"
        self.assertFalse(verify_chain(approved.audit))

    def test_unsafe_proposals_are_blocked(self):
        remediator = Remediator("approved", {})
        blocked = [
            {"action": "shell", "target": "credit-workload", "params": {"cmd": "rm -rf /"}},
            {"action": "delete_data", "target": "credit-workload", "params": {}},
            {"action": "scale_replicas", "target": "prod-eks", "params": {"replicas": 2}},
            {"action": "scale_replicas", "target": "credit-workload", "params": {"replicas": 50}},
            {"action": "scale_replicas", "target": "credit-workload", "params": {"replicas": 2, "x": 1}},
        ]
        for proposal in blocked:
            self.assertEqual(remediator.apply(proposal, self.incident, "op")["outcome"], "blocked_by_policy")
        low = {"id": "inc-2", "confidence": 0.1}
        risky = {"action": "rollback_deployment", "target": "credit-workload", "params": {}}
        self.assertEqual(remediator.apply(risky, low, "op")["outcome"], "blocked_by_policy")


class EngineTests(unittest.TestCase):
    def test_detect_and_plan_on_fault_injection(self):
        points = [(float(t), 0.0) for t in range(30)] + [(float(t), 0.3) for t in range(30, 40)]
        signals = {"error_ratio": points, "p95_latency_s": [(p[0], 0.01) for p in points],
                   "chaos_errors": [(p[0], 1.0) for p in points], "chaos_latency": [],
                   "rps": [(p[0], 20.0) for p in points]}
        findings = engine.detect(signals)
        self.assertEqual(findings["error_ratio"]["state"], "anomalous")
        self.assertEqual(findings["p95_latency_s"]["state"], "normal")
        incident, proposals = engine.plan(findings, signals)
        self.assertEqual(incident["probable_cause"], "active fault injection")
        self.assertEqual(proposals[0]["action"], "clear_fault_injection")
        self.assertEqual(engine.predict(signals, capacity_rps=10)["replicas"]["replicas"], 3)

    def test_sources_must_be_loopback(self):
        for url in ("http://10.1.1.1:9090", "https://127.0.0.1:9090", "http://example.com:80", "http://127.0.0.1"):
            with self.assertRaises(ValueError):
                engine.loopback(url)


class EvaluationTests(unittest.TestCase):
    def test_small_evaluation_reports_baselines(self):
        report = evaluation.evaluate(range(1, 6))
        self.assertIn("static_threshold", report["detection"])
        self.assertIn("temporal_only_baseline", report["rca"])
        self.assertIn("naive", report["forecast"]["mean_mase"])
        self.assertEqual(report["scope"], "synthetic scenarios; no production data")


if __name__ == "__main__":
    unittest.main()
