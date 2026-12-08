"""AIOps consolidation study (REAUDITORIA section 5): rule semantics, generator labels, no leakage, governance."""

import random
import unittest

from cloud360.aiops import forecast, study, vps_watch


class WatchRuleTests(unittest.TestCase):
    def test_effect_floor_only_removes_alarms(self):
        rng = random.Random(3)
        for _ in range(20):
            base = rng.uniform(0.1, 0.8)
            values = [base + rng.gauss(0, 0.01) for _ in range(120)]
            values[rng.randrange(60, 120)] += rng.uniform(0.0, 0.3)
            flags = vps_watch.signal_flags(values, 0.85)
            for end in range(11, 121):
                with_effect = vps_watch.alarm_at(values, flags, 0.85, end, True)[0]
                level_only = vps_watch.alarm_at(values, flags, 0.85, end, True, min_effect=None)[0]
                self.assertLessEqual(with_effect, level_only)

    def test_flat_disk_is_normal_and_outage_is_detected(self):
        check = study.vps_watch_is_recommend_only()
        self.assertEqual(check["flat_disk_state"], "normal")
        self.assertIn("showcase_down", check["incident_symptoms"])
        self.assertFalse(check["executed"])

    def test_static_breach_still_alarms_with_both_floors(self):
        values = [0.2] * 30 + [0.9] * 3
        flags = vps_watch.signal_flags(values, 0.85)
        self.assertTrue(vps_watch.alarm_at(values, flags, 0.85, len(values), True)[0])


class GeneratorLabelTests(unittest.TestCase):
    def test_actionable_windows_cross_the_limit_within_the_horizon(self):
        for kind in study.FLOOR_KINDS:
            for resource in study.RESOURCES:
                case = study.floor_case(kind, resource, 0)
                for window in case["windows"]:
                    reach = case["values"][window["start"]:window["start"] + study.HORIZON]
                    crosses = max(reach) >= case["limit"]
                    self.assertEqual(crosses, window["actionable"], (kind, resource))

    def test_generators_are_deterministic(self):
        self.assertEqual(study.floor_case("noisy", "cpu", 4), study.floor_case("noisy", "cpu", 4))
        self.assertEqual(study.incident_series("cache_failure", 2)["series"],
                         study.incident_series("cache_failure", 2)["series"])

    def test_remediation_rerun_matches_until_the_fix(self):
        before = study.incident_series("recovery_after_remediation", 1)
        fix = before["onset"] + 4
        after = study.incident_series("recovery_after_remediation", 1, end_override=fix)
        for key, values in before["series"].items():
            self.assertEqual(values[:fix], after["series"][key][:fix], key)

    def test_catalogue_has_22_scenarios_with_known_services(self):
        self.assertEqual(len(study.INCIDENTS), 22)
        for name, spec in study.INCIDENTS.items():
            for effect in spec["effects"]:
                self.assertIn((effect["service"], effect["signal"]), study.SIGNALS, name)
            self.assertTrue(set(spec["roots"]) <= set(study.GRAPH), name)


class DeclarationTests(unittest.TestCase):
    def alarms(self, starts, length):
        flags = [False] * study.LENGTH_B
        for start in starts:
            for t in range(start, start + length):
                flags[t] = True
        return {("api-1", "latency"): flags}

    def test_short_alarm_from_one_spike_is_not_an_incident(self):
        declared, _, _, early = study.declare(self.alarms([100], study.TAIL), not_before=0)
        self.assertIsNone(declared)
        self.assertEqual(early, [])

    def test_alarm_before_the_window_counts_as_false_declaration(self):
        declared, onsets, _, early = study.declare(self.alarms([60, 150], study.PERSISTENCE), not_before=145)
        self.assertEqual((declared, early), (150, [60]))
        self.assertEqual(onsets, {"api-1": 150})


class ForecastSplitTests(unittest.TestCase):
    def test_calibration_never_reaches_the_test_segment(self):
        origins = study.calibration_origins(study.TEST_START)
        self.assertLessEqual(max(origins) + study.HORIZON_C, study.TEST_START)

    def test_moving_average_is_a_compared_model(self):
        self.assertIn("moving_average", forecast.MODELS)
        self.assertEqual(forecast.moving_average([1.0, 2.0, 3.0], 2, window=2), [2.5, 2.5])


class EvidenceTests(unittest.TestCase):
    def test_rule_for_is_parsed(self):
        text = "  - alert: Cloud360ShowcaseDown\n    expr: up == 0\n    for: 5m\n  - alert: Other\n    for: 10m\n"
        self.assertEqual(study.rule_for_seconds(text), 300)

    def test_unverified_drill_artifact_is_not_used(self):
        index = {"aiops_vps_2026_12_08": {"runs": [{"run_id": "x", "kind": "drill", "artifact": "missing.json",
                                                    "sha256": "0" * 64}]}}
        self.assertEqual(study.drill_analysis(index)["drills"], [{"run_id": "x", "verified": False}])

    def test_remediation_policy_blocks_out_of_sandbox_and_shell(self):
        row = study.run_incident("recovery_after_remediation", 0)
        remediation = row["watch"].get("remediation")
        self.assertIsNotNone(remediation)
        self.assertEqual(remediation["policy_blocks"], ["blocked_by_policy", "blocked_by_policy"])
        self.assertTrue(remediation["audit_chain_verified"])
        self.assertTrue(all(target == "lab-worker" for target in remediation["executed_targets"]))


if __name__ == "__main__":
    unittest.main()


class StudyViewTests(unittest.TestCase):
    def test_view_without_registration_has_no_evidence(self):
        from cloud360 import platform
        self.assertEqual(platform.aiops_study_view({})["state"], "NO_EVIDENCE")

    def test_view_refuses_a_tampered_artifact(self):
        from cloud360 import platform
        index = {"aiops_study_x": {"runs": [{"run_id": "r", "finished_utc": "2026-12-08T00:00:00",
                                             "artifact": "_private/cloud360/evidence/aiops_study/none.json",
                                             "sha256": "0" * 64}]}}
        self.assertIn(platform.aiops_study_view(index)["state"], ("EVIDENCE_MISSING", "EVIDENCE_INVALID"))

    def test_route_and_mcp_section_are_wired(self):
        from cloud360 import dashboard, mcp_readonly
        self.assertIn("/api/v1/aiops/study", dashboard.PLATFORM_ROUTES)
        self.assertIn("study", mcp_readonly.TOOLS["cloud360_aiops"][2]["section"]["enum"])
