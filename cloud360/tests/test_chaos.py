from pathlib import Path
import unittest

from cloud360 import chaos, chaos_proof
from tools import lab

ROOT = Path(__file__).resolve().parents[2]
LAB = {"cloud360.lab": "true", "com.docker.compose.project": "cloud360-lab"}


def labels(service):
    return {**LAB, "com.docker.compose.service": service}


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def experiment(log, clock, inject=None, steady=True, recovered_after=1):
    calls = {"recovered": 0}

    def recovered():
        calls["recovered"] += 1
        return calls["recovered"] >= recovered_after, {}

    def default_inject():
        log.append("inject")
        clock.sleep(2)
        return {"fault": "x"}

    return chaos.Experiment("x", "h", ("pg-dbre",), 5, lambda: (steady, {}), inject or default_inject,
                            lambda: log.append("rollback"), recovered, recovery_seconds=3)


class BlastRadiusTests(unittest.TestCase):
    def test_only_declared_lab_containers_are_accepted(self):
        chaos.assert_in_blast_radius("pg-dbre", labels("pg-dbre"), ("pg-dbre",))
        cases = [("pg-dbre", {}, ("pg-dbre",)),  # no labels: an unknown container
                 ("pg-dbre", {**labels("pg-dbre"), "com.docker.compose.project": "other"}, ("pg-dbre",)),
                 ("postgres", labels("postgres"), ("pg-dbre",)),  # lab container, not declared
                 ("pg-dbre", labels("postgres"), ("pg-dbre",))]  # name and label disagree
        for service, found, allowed in cases:
            with self.subTest(service=service, found=found), self.assertRaises(chaos.BlastRadiusError):
                chaos.assert_in_blast_radius(service, found, allowed)

    def test_run_refuses_before_any_fault_outside_the_radius(self):
        log, clock = [], FakeClock()
        with self.assertRaises(chaos.BlastRadiusError):
            chaos.run(experiment(log, clock), lambda service: {}, clock, clock.sleep)
        self.assertEqual(log, [])


class RunnerTests(unittest.TestCase):
    def test_steady_state_failure_aborts_without_injecting(self):
        log, clock = [], FakeClock()
        record = chaos.run(experiment(log, clock, steady=False), labels, clock, clock.sleep)
        self.assertEqual((record["status"], record["reason"], log), ("ABORTED", "steady_state_not_met", []))

    def test_rollback_runs_even_when_the_fault_fails(self):
        log, clock = [], FakeClock()

        def broken():
            raise RuntimeError("docker pause failed")

        record = chaos.run(experiment(log, clock, inject=broken), labels, clock, clock.sleep)
        self.assertEqual(log, ["rollback"])
        self.assertEqual(record["status"], "FAIL")
        self.assertIn("docker pause failed", record["injection"]["error"])

    def test_pass_needs_deadline_and_recovery(self):
        log, clock = [], FakeClock()
        record = chaos.run(experiment(log, clock, recovered_after=3), labels, clock, clock.sleep)
        self.assertEqual((record["status"], log), ("PASS", ["inject", "rollback"]))
        self.assertEqual(record["recovered"]["after_rollback_s"], 1.0)
        slow = chaos.run(experiment([], clock, recovered_after=100), labels, clock, clock.sleep)
        self.assertEqual(slow["status"], "FAIL")  # never recovered within the 3 s budget

        def long_fault():
            clock.sleep(9)  # beyond the 5 s deadline
            return {}

        late = chaos.run(experiment([], clock, inject=long_fault), labels, clock, clock.sleep)
        self.assertEqual((late["status"], late["within_deadline"]), ("FAIL", False))


class MeasurementTests(unittest.TestCase):
    LOG = "\n".join(("2026-12-03T20:00:00.000000000Z OK 1", "2026-12-03T20:00:01.500000000Z OK 2",
                     "2026-12-03T20:00:03.250000000Z FAIL 3", "2026-12-03T20:00:05.000000000Z OK 4",
                     "2026-12-03T20:00:05.100000000Z DONE 4", "garbage"))

    def test_probe_log_parsing_and_windows(self):
        rows = chaos.probe_lines(self.LOG)
        self.assertEqual([row[1:] for row in rows], [("OK", 1), ("OK", 2), ("FAIL", 3), ("OK", 4)])
        self.assertAlmostEqual(rows[1][0] - rows[0][0], 1.5, places=6)
        self.assertEqual(chaos.window(rows, rows[1][0], rows[3][0]), {"attempts": 3, "ok": 2, "fail": 1})
        self.assertEqual(chaos.first_ok_after(rows, rows[2][0])[2], 4)

    def test_recovery_point_counts_lost_rows_and_holes(self):
        rows = chaos.probe_lines(self.LOG)
        disaster = rows[3][0] - 0.5  # after seq 2 and the failed 3, before 4
        point = chaos.recovery_point(rows, restored={1}, disaster=disaster)
        self.assertEqual((point["acknowledged"], point["restored"], point["lost_rows"]), (2, 1, 1))
        self.assertAlmostEqual(point["rpo_s"], 4.5, places=3)
        self.assertEqual(point["holes_before_backup_point"], [])
        self.assertEqual(chaos.recovery_point(rows, restored={2}, disaster=disaster)["holes_before_backup_point"], [1])


class ChaosProfileTests(unittest.TestCase):
    def setUp(self):
        compose = (ROOT / "cloud360/labs/compose.yml").read_text(encoding="utf-8")
        self.block = compose.split("# --- profile: chaos", 1)[1].split("# --- profile: loadtest", 1)[0]

    def test_chaos_targets_are_hardened_and_have_no_host_ports(self):
        self.assertIn("chaos", lab.PROFILES)
        self.assertNotIn("ports:", self.block)
        self.assertNotIn("docker.sock", self.block)
        for line in ('cap_drop: ["ALL"]', "no-new-privileges:true", "read_only: true", 'user: "70:70"'):
            self.assertEqual(self.block.count(line), 2, line)
        memory = self.block.split("chaos-memory:", 1)[1]
        for line in ("mem_limit: 48m", "memswap_limit: 48m", "network_mode: none", "restart: on-failure:2"):
            self.assertIn(line, memory)

    def test_probe_is_time_bounded(self):
        script = (ROOT / "cloud360/labs/chaos/probe.sh").read_text(encoding="utf-8")
        self.assertIn("PROBE_SECONDS", script)
        self.assertIn("timeout 3 psql", script)
        self.assertLessEqual(max(chaos_proof.PROBE_S.values()), 60)


if __name__ == "__main__":
    unittest.main()
