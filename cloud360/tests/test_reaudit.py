"""Tests for the re-audit additions: AIOps on the real VPS, catalog proof levels, the proven filter and the
AIOps reading of the HAProxy failover. All offline, on synthetic inputs."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloud360 import catalog, dashboard, lb_proof, platform
from cloud360.aiops import vps_watch


def series(values, start=1_000_000, step=60):
    return [(start + i * step, v) for i, v in enumerate(values)]


def healthy(points=60, disk=0.26, wobble=0.0):
    flat = {"cpu_busy": 0.2, "memory_used": 0.27, "load1_per_cpu": 0.1, "showcase_memory_mb": 40.0,
            "error_ratio": 0.0, "p95_latency_s": 0.005, "showcase_down": 0.0, "rps": 0.5}
    signals = {name: series([value] * points) for name, value in flat.items()}
    # A flat disk with tiny wobble: statistically "new" but far from its limit.
    signals["disk_used"] = series([disk + (wobble if i == points - 2 else 0.0) for i in range(points)])
    return signals


class VpsWatchTests(unittest.TestCase):
    def test_flat_disk_far_from_limit_is_not_an_incident(self):
        findings, _, incident, decisions = vps_watch.analyse(healthy(wobble=0.01), [], 0)
        self.assertEqual(findings["disk_used"]["state"], "normal")
        self.assertIsNone(incident)
        self.assertEqual(decisions, [])

    def test_outage_ranks_the_showcase_first_and_actions_are_blocked(self):
        signals = healthy()
        signals["showcase_down"] = series([0.0] * 50 + [1.0] * 10)
        findings, _, incident, decisions = vps_watch.analyse(signals, [], 0)
        self.assertEqual(findings["showcase_down"]["state"], "anomalous")
        self.assertEqual(incident["diagnosis"]["hypotheses"][0]["service"], "cloud360-showcase")
        self.assertNotIn("disk_used", incident["symptoms"])
        self.assertTrue(decisions)
        self.assertTrue(all(d["outcome"] != "executed" for d in decisions))

    def test_saturation_near_limit_is_still_flagged(self):
        signals = healthy()
        signals["disk_used"] = series([0.5] * 50 + [0.9] * 10)
        findings, _, incident, _ = vps_watch.analyse(signals, [], 0)
        self.assertEqual(findings["disk_used"]["state"], "anomalous")
        self.assertIn("disk_used", incident["symptoms"])

    def test_short_series_is_insufficient_not_normal(self):
        findings, _, incident, _ = vps_watch.analyse({"cpu_busy": series([0.2] * 5)}, [], 0)
        self.assertEqual(findings["cpu_busy"]["state"], "insufficient_data")
        self.assertIsNone(incident)


class AiopsVpsViewTests(unittest.TestCase):
    def write(self, root, name, record):
        data = json.dumps(record).encode()
        path = root / "_private/cloud360/evidence/aiops_vps" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return {"artifact": path.relative_to(root).as_posix(), "sha256": sha256(data).hexdigest()}

    def test_no_evidence(self):
        self.assertEqual(platform.aiops_vps_view({})["state"], "NO_EVIDENCE")

    def test_reads_the_latest_run_of_each_kind_and_checks_hashes(self):
        with TemporaryDirectory() as folder, patch.object(platform, "ROOT", Path(folder)):
            root = Path(folder)
            watch = self.write(root, "w.json", {"run_id": "w1", "status": "PASS", "latest": {"cpu_busy": 0.2},
                                                "findings": {"disk_used": {"state": "normal"}}, "checks": []})
            drill = self.write(root, "d.json", {"run_id": "d2", "status": "PASS", "checks": [],
                                                "measured": {"mttd_aiops_s": 40}, "timeline": []})
            bad = dict(self.write(root, "r.json", {"run_id": "r1", "status": "PASS"}), sha256="0" * 64)
            index = {"aiops_vps_2026_12_08": {"runs": [
                {"kind": "watch", "finished_utc": "2026-12-08T01", **watch},
                {"kind": "drill", "finished_utc": "2026-12-08T02", "run_id": "d1", "artifact": "missing.json",
                 "sha256": "0" * 64},
                {"kind": "drill", "finished_utc": "2026-12-08T03", **drill},
                {"kind": "replay", "finished_utc": "2026-12-08T04", "run_id": "r1", **bad}]}}
            view = platform.aiops_vps_view(index)
        self.assertEqual(view["state"], "REAL_READ_ONLY")
        self.assertEqual(view["watch"]["latest"], {"cpu_busy": 0.2})
        self.assertEqual(view["watch"]["anomalous"], [])
        self.assertEqual(view["drill"]["run_id"], "d2")
        self.assertEqual(view["replay"]["state"], "EVIDENCE_MISSING")


class CatalogProofLevelTests(unittest.TestCase):
    def test_reviewed_proof_needs_a_pass_run_with_the_right_prefix(self):
        services = {"oci.virtual-machine": {}}
        good = {"oracle_showcase_2026_12_08": {"status": "PASS", "runs": [
            {"run_id": "cloud360-oracle-verify-abc", "status": "PASS", "finished_utc": "2026-12-08"}]}}
        rows = catalog.extended_proofs(good, services)["oci.virtual-machine"]
        self.assertEqual(rows[0]["level"], "REAL_ACTIVE")
        failed = {"oracle_showcase_2026_12_08": {"status": "PASS", "runs": [
            {"run_id": "cloud360-oracle-verify-abc", "status": "FAIL", "finished_utc": "2026-12-08"}]}}
        self.assertEqual(catalog.extended_proofs(failed, services), {})

    def test_a_missing_or_tampered_artifact_does_not_count(self):
        index = {"oracle_showcase_2026_12_08": {"status": "PASS", "runs": [
            {"run_id": "cloud360-oracle-verify-abc", "status": "PASS", "finished_utc": "2026-12-08",
             "artifact": "_private/cloud360/evidence/none/missing.json", "sha256": "0" * 64}]}}
        self.assertEqual(catalog.extended_proofs(index, {"oci.virtual-machine": {}}), {})

    def test_paths_outside_the_evidence_folder_are_refused(self):
        index = {"oracle_showcase_2026_12_08": {"status": "PASS", "runs": [
            {"run_id": "cloud360-oracle-verify-abc", "status": "PASS", "artifact": "../secret.json",
             "sha256": "0" * 64}]}}
        self.assertEqual(catalog.extended_proofs(index, {"oci.virtual-machine": {}}), {})

    def test_a_substitute_in_the_sweep_gives_no_credit(self):
        with TemporaryDirectory() as folder, patch.object(catalog, "ROOT", Path(folder)):
            data = json.dumps({"services": {
                "aws.configuration-policy": {"level": "DATA_PLANE", "service": "SSM Parameter Store"},
                "aws.secrets-manager": {"level": "DATA_PLANE", "service": "Secrets Manager"}}}).encode()
            path = Path(folder) / "_private/cloud360/evidence/floci_sweep/s.json"
            path.parent.mkdir(parents=True)
            path.write_bytes(data)
            index = {"floci_sweep_x": {"status": "PASS", "runs": [
                {"run_id": "cloud360-floci-sweep-1", "status": "PASS", "finished_utc": "t",
                 "artifact": "_private/cloud360/evidence/floci_sweep/s.json", "sha256": sha256(data).hexdigest()}]}}
            found = catalog.extended_proofs(index, {"aws.configuration-policy": {}, "aws.secrets-manager": {}})
        self.assertEqual(list(found), ["aws.secrets-manager"])

    def test_levels_are_ordered_strongest_first(self):
        self.assertEqual(list(catalog.PROOF_LEVELS)[0], "REAL_ACTIVE")
        self.assertEqual(list(catalog.PROOF_LEVELS)[-1], "NOT_VERIFIED")


class ProvenFilterTests(unittest.TestCase):
    def test_proven_keeps_only_services_with_some_proof(self):
        row = {"provider": "aws", "service_name": "S", "category": "c", "runtime_status": "NOT_VERIFIED"}
        payload = {"services": [dict(row, id="aws.a", proof_level="REAL_VALIDATED"),
                                dict(row, id="aws.b", proof_level="NOT_VERIFIED"), dict(row, id="aws.c")]}
        state = ({"state": "CURRENT_V1"}, payload)
        self.assertEqual(dashboard.services_view({}, "proven=0", state)["total"], 3)
        proven = dashboard.services_view({}, "proven=1", state)
        self.assertEqual([r["id"] for r in proven["items"]], ["aws.a"])
        with self.assertRaises(ValueError):
            dashboard.services_view({}, "proven=2", state)


class LoadBalancerAiopsTests(unittest.TestCase):
    def test_aiops_on_failover_blames_only_the_dead_replica(self):
        proof = lb_proof.Proof(duration=1, vus=1)
        up = {name: 0.0 for name in lb_proof.REPLICAS}
        samples = [(t * 0.5, dict(up, r2=1.0 if 4 <= t < 12 else 0.0)) for t in range(20)]
        with patch("builtins.print"):
            proof.aiops_on_failover(samples)
        results = {c["name"]: c["status"] for c in proof.checks}
        self.assertEqual(results, {"aiops_flags_only_the_dead_replica": "PASS",
                                   "aiops_rca_points_to_dead_replica": "PASS",
                                   "aiops_does_not_act_without_approval": "PASS"})


class FlociSweepClassificationTests(unittest.TestCase):
    def run_cycle(self, code, message, status=400):
        from botocore.exceptions import ClientError
        from cloud360 import floci_sweep_proof as sweep

        def cycle(make):
            raise ClientError({"Error": {"Code": code, "Message": message},
                               "ResponseMetadata": {"HTTPStatusCode": status}}, "Op")
        runner = sweep.Sweep()
        with patch("builtins.print"):
            runner.service("aws.x", "X", cycle, True, None)
        return runner.services["aws.x"]["level"]

    def test_emulator_saying_it_does_not_support_is_unsupported(self):
        self.assertEqual(self.run_cycle("BadRequestException", "Only capacity reservation pools are supported."),
                         "UNSUPPORTED")
        self.assertEqual(self.run_cycle("NotImplemented", "x", 501), "UNSUPPORTED")

    def test_a_broken_cycle_stays_failed(self):
        self.assertEqual(self.run_cycle("ValidationException", "Value at 'name' failed to satisfy constraint"),
                         "FAILED")


class CapabilityAuditTests(unittest.TestCase):
    def test_artifact_states(self):
        from tools import capability_audit as ca
        with TemporaryDirectory() as folder, patch.object(ca, "ROOT", Path(folder)):
            path = Path(folder) / "_private/x.json"
            path.parent.mkdir()
            path.write_bytes(b"{}")
            digest = sha256(b"{}").hexdigest()
            self.assertEqual(ca.artifact_state({"artifact": "_private/x.json", "sha256": digest}), "OK")
            self.assertEqual(ca.artifact_state({"artifact": "_private/x.json", "sha256": "0" * 64}), "MISMATCH")
            self.assertEqual(ca.artifact_state({"artifact": "_private/y.json", "sha256": digest}), "ABSENT")
            self.assertEqual(ca.artifact_state({"artifact": "../x.json", "sha256": digest}), "UNSAFE_PATH")
            self.assertEqual(ca.artifact_state({"run_id": "r"}), "NO_ARTIFACT")

    def test_secret_scan_flags_values_but_not_pattern_definitions(self):
        from tools import capability_audit as ca
        fake = "AKIA" + "ABCDEFGHIJKLMNOP"
        with TemporaryDirectory() as folder, patch.object(ca, "ROOT", Path(folder)):
            (Path(folder) / "a.py").write_text(f'key = "{fake}"\n', encoding="utf-8")
            (Path(folder) / "b.py").write_text('P = r"(?:AKIA|ASIA)[0-9A-Z]{16}"\n', encoding="utf-8")
            (Path(folder) / "c.md").write_text("remote git@github.com:org/repo.git\n", encoding="utf-8")
            scanned, secrets, emails = ca.scan_tracked(["a.py", "b.py", "c.md"])
        self.assertEqual(scanned, 3)
        self.assertEqual([(s["file"], s["line"]) for s in secrets], [("a.py", 1)])
        self.assertNotIn(fake, json.dumps(secrets))
        self.assertEqual(emails, [])

    def test_reproof_rows_map_to_modules_even_with_arguments(self):
        from tools import capability_audit as ca
        registry = {"modules": [{"id": "postgres_dbre", "code": ["cloud360/postgres_proof.py"]},
                                {"id": "other", "code": ["cloud360/x.py"]}]}
        results = {"postgres_proof": {"proof": "postgres_proof", "module": "cloud360.postgres_proof --bootstrap",
                                      "status": "PASS", "started_utc": "t", "seconds": 1}}
        self.assertEqual(list(ca.reproof_by_module(registry, results)), ["postgres_dbre"])


if __name__ == "__main__":
    unittest.main()
