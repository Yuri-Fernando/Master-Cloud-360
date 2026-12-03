"""PR-21 · Lab E MLOps proof: signed registry, promotion gate, shadow, canary, rollback and drift.

Runs fully in process on synthetic data (no network, no containers, no cloud). The registry
lives in a run-owned temporary folder; its hash-chained audit log is copied into the evidence.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from cloud360 import mlops_registry as m
from cloud360.serverless import scoring_core

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr21"
STAGING = Path("D:/Claude Temp/staging/cloud360-mlops")
DRIFT_SHIFT = {"debt_ratio": lambda v: v * 1.4 + 0.1, "utilization": lambda v: v + 0.1}
SEEDS = {"train": 21, "holdout": 22, "stable_window": 23, "drifted_window": 24}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr21-mlops-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}

    def check(self, name, status, **detail):
        status = status if isinstance(status, str) else ("PASS" if status else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str)[:300]}", flush=True)
        return status == "PASS"

    def refused(self, name, expected, action):
        try:
            action()
        except m.Rejected as exc:
            return self.check(name, exc.reason == expected, reason=exc.reason)
        return self.check(name, False, reason="accepted")

    def execute(self):
        started = utc()
        try:
            base = STAGING if STAGING.parent.is_dir() else None
            if base:
                base.mkdir(exist_ok=True)
            with TemporaryDirectory(prefix="registry-", dir=base) as folder:
                self.run(Path(folder))
        except Exception as error:  # record and still write evidence
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        return self.finish(started)

    def run(self, folder):
        lab, outsider = m.Signer(), m.Signer()
        registry = m.Registry(folder, trusted=[lab])
        self.facts["trusted_key_ids"], self.facts["untrusted_key_id"] = [lab.key_id], outsider.key_id
        data = {name: (m.synthetic(4000 if name == "train" else 2000, seed,
                                   DRIFT_SHIFT if name == "drifted_window" else None))
                for name, seed in SEEDS.items()}
        train, holdout = data["train"], data["holdout"]
        self.facts["data"] = {name: {"rows": len(rows), "seed": SEEDS[name],
                                     "positive_rate": round(sum(y for _, y in rows) / len(rows), 4)}
                              for name, rows in data.items()}

        # champion v1.0.0: the scorecard already served by the workload and the serverless lab
        v1 = registry.register(m.package(lab, "1.0.0", dict(scoring_core.COEFFICIENTS),
                                         training={"source": "scoring_core.COEFFICIENTS"}))
        self.check("signed_champion_registered", v1 == "1.0.0", version=v1)
        bootstrap = registry.gate(v1, holdout)
        self.check("champion_passes_absolute_gate", bootstrap["passed"], **bootstrap["candidate"])
        registry.promote(bootstrap)
        version, served = registry.serve(m.GOLDEN)
        expected = [row["pd"] for row in scoring_core.results(m.GOLDEN)]
        self.check("registry_serving_matches_scoring_core", version == "1.0.0" and
                   [round(pd, 6) for pd in served] == expected, version=version, pd=expected)

        # negative paths: each one must be refused with its own reason
        good = m.fit(train)
        tampered = m.package(lab, "1.1.0", good)
        tampered["artifact"] = tampered["artifact"].replace(b'"debt_ratio":', b'"debt_ratio":0.5+', 1)
        self.refused("tampered_artifact_rejected", "artifact_hash_mismatch", lambda: registry.register(tampered))
        forged = m.package(lab, "1.1.0", good)
        forged["manifest"] = {**forged["manifest"], "artifact_sha256": "0" * 64}
        self.refused("altered_manifest_rejected", "invalid_signature", lambda: registry.register(forged))
        self.refused("untrusted_signer_rejected", "untrusted_signer",
                     lambda: registry.register(m.package(outsider, "1.1.0", good)))
        self.refused("incompatible_features_rejected", "incompatible_features",
                     lambda: registry.register(m.package(lab, "1.1.0", good, features=m.FEATURES[:-1])))
        self.refused("out_of_scope_model_rejected", "out_of_scope_model",
                     lambda: registry.register(m.package(lab, "1.1.0", good, model="riskcredit-champion")))
        self.refused("parity_regression_rejected", "parity_regression",
                     lambda: registry.register(m.package(lab, "1.1.0", good, golden_from=scoring_core.COEFFICIENTS)))
        self.refused("older_version_rejected", "version_not_newer",
                     lambda: registry.register(m.package(lab, "0.9.0", good)))

        # candidate v1.1.0: refit on the synthetic training window
        training = {"rows": len(train), "seed": SEEDS["train"], "method": "IRLS logistic regression"}
        v11 = registry.register(m.package(lab, "1.1.0", good, training=training))
        self.check("retrained_candidate_registered", v11 == "1.1.0", coefficients=good)
        stable = [r for r, _ in data["stable_window"]]
        shadow = m.shadow(scoring_core.COEFFICIENTS, good, stable)
        _, live = registry.serve(stable)
        self.check("shadow_does_not_change_served_answers", shadow.pop("served") == live and
                   registry.champion() == "1.0.0", **shadow)
        self.facts["shadow"] = shadow
        ids = [f"req-{n}" for n in range(4000)]
        share = sum(m.canary_bucket(i, 10) for i in ids) / len(ids)
        sticky = all(m.canary_bucket(i, 10) == m.canary_bucket(i, 10) for i in ids[:200])
        self.check("canary_split_is_sticky_and_near_target", sticky and 0.08 <= share <= 0.12, share=share, target=0.10)
        decision = registry.gate(v11, holdout)
        self.facts["gate_v1_1_0"] = decision
        self.check("candidate_beats_champion_in_gate", decision["passed"],
                   candidate_auc=decision["candidate"]["auc"], champion_auc=decision["champion"]["auc"],
                   candidate_brier=decision["candidate"]["brier"], champion_brier=decision["champion"]["brier"])
        previous = registry.promote(decision)
        self.check("candidate_promoted", registry.champion() == "1.1.0" and previous == "1.0.0",
                   champion=registry.champion(), previous=previous)

        # a signed, schema-valid but worse model must stop at the gate
        worse = {**good, "utilization": -good["utilization"], "debt_ratio": good["debt_ratio"] * 0.3}
        v12 = registry.register(m.package(lab, "1.2.0", worse, training={"note": "deliberately degraded"}))
        bad = registry.gate(v12, holdout)
        self.check("regressed_candidate_blocked_by_gate", not bad["passed"] and "auc_regression" in bad["reasons"],
                   reasons=bad["reasons"], candidate_auc=bad["candidate"]["auc"], champion_auc=bad["champion"]["auc"])
        self.refused("blocked_candidate_cannot_be_promoted", "gate_failed", lambda: registry.promote(bad))
        self.check("champion_unchanged_after_refusal", registry.champion() == "1.1.0", champion=registry.champion())

        # rollback drill and roll forward
        before = registry.serve(m.GOLDEN)[1]
        target = registry.rollback("drill: post-promotion rollback exercise")
        restored = registry.serve(m.GOLDEN)
        self.check("rollback_restores_previous_champion", target == "1.0.0" and restored[0] == "1.0.0" and
                   [round(pd, 6) for pd in restored[1]] == expected, champion=restored[0])
        registry.promote(registry.gate(v11, holdout))
        self.check("roll_forward_restores_candidate", registry.serve(m.GOLDEN)[1] == before,
                   champion=registry.champion())

        # drift on live windows against the training reference
        steady = m.drift_report(train, data["stable_window"])
        drifted = m.drift_report(train, data["drifted_window"])
        self.facts["drift"] = {"stable_window": steady, "drifted_window": drifted}
        self.check("stable_window_has_no_drift", steady["status"] == "OK", max_psi=steady["max_psi"])
        flagged = {name for name, row in drifted["features"].items() if row["status"] != "OK"}
        alerted = sorted(name for name, row in drifted["features"].items() if row["status"] == "ALERT")
        self.check("drifted_window_raises_alert", drifted["status"] == "ALERT" and flagged == set(DRIFT_SHIFT),
                   flagged={name: drifted["features"][name] for name in sorted(flagged)}, alerted=alerted)
        registry.record("drift_alert", registry.champion(), features=sorted(flagged), action="recommend_retrain_review",
                        executed=False)
        after_drift = registry.evaluate(registry.champion(), data["drifted_window"])
        self.facts["champion_on_drifted_window"] = after_drift
        self.check("drift_alert_is_recommend_only", registry.champion() == "1.1.0", champion=registry.champion(),
                   auc_on_drifted_window=after_drift["auc"])

        # audit trail integrity
        entries = registry.verify_chain()
        events = [e["event"] for e in registry._entries()]
        self.check("audit_chain_verifies", entries == len(events), entries=entries)
        self.check("audit_records_every_decision", {"registered", "rejected", "gate", "promoted", "promotion_refused",
                                                    "rolled_back", "drift_alert"} <= set(events),
                   counts={name: events.count(name) for name in sorted(set(events))})
        lines = registry.audit_path.read_text(encoding="utf-8").splitlines()
        self.facts["audit_log"] = [json.loads(line) for line in lines]
        edited = lines[:]
        row = json.loads(edited[2])
        row["detail"]["reason"] = "edited"
        edited[2] = json.dumps(row, sort_keys=True)
        registry.audit_path.write_text("\n".join(edited) + "\n", encoding="utf-8")
        self.refused("audit_tamper_detected", "audit_chain_broken", registry.verify_chain)
        self.facts["latency_p95_us"] = {k: decision[k]["p95_us"] for k in ("candidate", "champion")}
        self.facts["real_model"] = {"model": "riskcredit-champion", "approval_status": "PendingManualApproval",
                                    "in_scope": False}

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(row["status"] == "PASS" for row in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "in-process lab registry for the synthetic lab-scorecard family; Ed25519 signed manifests, "
                           "promotion gate, shadow, canary split, rollback drill, PSI drift; no network or cloud",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, sort_keys=True, default=str).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(row["status"] == "PASS" for row in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
