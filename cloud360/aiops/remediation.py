"""Governed remediation: typed actions, allowlists, policy checks, approval and audit.

No action ever runs a shell command or an LLM-produced string. Each action is a typed
function with validated parameters, bound to sandbox targets, with an idempotency key
and a rollback. Modes: ``recommend_only`` (default), ``dry_run`` and ``approved``
(execution only on disposable sandbox targets after explicit approval).
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from threading import Lock

MODES = ("recommend_only", "dry_run", "approved")
SANDBOX_TARGETS = {"credit-workload", "loadgen", "lab-worker"}
FORBIDDEN_KINDS = {"delete_data", "iam_change", "cloud_api", "shell"}


def _param_range(name, low, high):
    def check(params):
        value = params.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f"{name} must be within [{low}, {high}]")
    return check


ACTIONS = {
    "clear_fault_injection": {"risk": "low", "params": {}, "rollback": "none_needed",
                              "description": "Remove active lab fault injection (stops the induced incident)"},
    "stop_load_test": {"risk": "low", "params": {}, "rollback": "rerun_profile",
                       "description": "Interrupt the running load test"},
    "set_concurrency_limit": {"risk": "medium", "params": {"limit": _param_range("limit", 1, 64)},
                              "rollback": "restore_previous_limit",
                              "description": "Bound in-flight requests (bulkhead/backpressure)"},
    "scale_replicas": {"risk": "medium", "params": {"replicas": _param_range("replicas", 1, 5)},
                       "rollback": "restore_previous_replicas",
                       "description": "Adjust replicas within a hard cap"},
    "restart_workload": {"risk": "medium", "params": {}, "rollback": "none_needed",
                         "description": "Restart a disposable workload process"},
    "rollback_deployment": {"risk": "high", "params": {}, "rollback": "redeploy_previous",
                            "description": "Return to the previous workload version"},
    "notify_incident": {"risk": "low", "params": {}, "rollback": "none_needed",
                        "description": "Record and notify the incident"},
}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PolicyError(ValueError):
    pass


class Remediator:
    def __init__(self, mode="recommend_only", executors=None, audit_path=None,
                 min_confidence=0.5, max_actions_per_incident=3):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.mode, self.executors = mode, dict(executors or {})
        self.audit_path = Path(audit_path) if audit_path else None
        self.min_confidence, self.max_actions = min_confidence, max_actions_per_incident
        self.audit, self.done, self.lock = [], set(), Lock()

    def record(self, entry):
        entry = {"at": utc(), **entry}
        with self.lock:
            entry["previous_sha256"] = self.audit[-1]["sha256"] if self.audit else None
            entry["sha256"] = sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
            self.audit.append(entry)
            if self.audit_path:
                self.audit_path.parent.mkdir(parents=True, exist_ok=True)
                with self.audit_path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry

    def validate(self, proposal, incident):
        kind, target, params = proposal.get("action"), proposal.get("target"), proposal.get("params", {})
        if kind in FORBIDDEN_KINDS or kind not in ACTIONS:
            raise PolicyError(f"action not in allowlist: {kind}")
        if target not in SANDBOX_TARGETS:
            raise PolicyError(f"target outside the sandbox allowlist: {target}")
        spec = ACTIONS[kind]
        if set(params) != set(spec["params"]):
            raise PolicyError(f"unexpected parameters for {kind}")
        for check in spec["params"].values():
            check(params)
        if incident.get("confidence", 0.0) < self.min_confidence and spec["risk"] != "low":
            raise PolicyError("confidence below the policy threshold for a non-trivial action")
        if spec["rollback"] is None:
            raise PolicyError("action without rollback")
        used = sum(1 for entry in self.audit if entry.get("incident") == incident["id"]
                   and entry.get("outcome") == "executed")
        if used >= self.max_actions:
            raise PolicyError("action budget for this incident exhausted")
        return spec

    def apply(self, proposal, incident, approved_by=None):
        key = sha256(json.dumps([incident["id"], proposal], sort_keys=True).encode()).hexdigest()[:16]
        base = {"incident": incident["id"], "action": proposal.get("action"), "target": proposal.get("target"),
                "params": proposal.get("params", {}), "idempotency_key": key, "mode": self.mode}
        try:
            spec = self.validate(proposal, incident)
        except (PolicyError, ValueError) as error:
            return self.record({**base, "outcome": "blocked_by_policy", "reason": str(error)})
        if key in self.done:
            return self.record({**base, "outcome": "duplicate_ignored"})
        if self.mode == "recommend_only":
            return self.record({**base, "outcome": "recommended", "risk": spec["risk"],
                                "rollback": spec["rollback"]})
        if self.mode == "dry_run":
            return self.record({**base, "outcome": "dry_run_ok", "risk": spec["risk"], "rollback": spec["rollback"]})
        if not approved_by:
            return self.record({**base, "outcome": "awaiting_approval"})
        executor = self.executors.get(proposal["action"])
        if executor is None:
            return self.record({**base, "outcome": "blocked_by_policy", "reason": "no executor bound for action"})
        try:
            detail = executor(proposal["target"], **proposal.get("params", {}))
        except Exception as error:
            return self.record({**base, "outcome": "failed", "approved_by": approved_by,
                                "reason": type(error).__name__})
        self.done.add(key)
        return self.record({**base, "outcome": "executed", "approved_by": approved_by, "detail": detail})


def verify_chain(entries):
    previous = None
    for entry in entries:
        body = {key: value for key, value in entry.items() if key != "sha256"}
        if entry["previous_sha256"] != previous:
            return False
        if sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != entry["sha256"]:
            return False
        previous = entry["sha256"]
    return True
