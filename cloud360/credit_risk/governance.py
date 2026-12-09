"""Governed lifecycle on top of the existing lab registry (``cloud360.mlops_registry``), not a second registry.

The registry keeps the technical semantics (signature, hash, schema, version order, golden parity,
promotion gate, rollback, hash-chained audit). This layer adds what the TXT §16 asks for the SYNTHETIC
family only: a declared lab approver distinct from the model owner (segregation of duties), a review due
date, and the rule "an overdue review blocks promotion but not an authorised rollback".

The RiskCredit champion never enters: ``out_of_scope_model`` is the registry's own refusal, and its card
stays PendingManualApproval / HIGH. Technical approval (the gate) is not human approval.
"""
from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path

from cloud360 import mlops_registry as reg

LAB_OWNER = "lab-model-owner (synthetic identity)"
LAB_APPROVER = "lab-independent-reviewer (synthetic identity)"


class Governed:
    def __init__(self, root: Path, signer: reg.Signer, review_days: int):
        self.registry = reg.Registry(root, trusted=[signer])
        self.signer, self.review_days = signer, review_days
        self.state_path = Path(root) / "governance.json"
        if not self.state_path.exists():
            self.state_path.write_text("{}", encoding="utf-8")

    def _state(self):
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def _save(self, state):
        self.state_path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")

    def register(self, version: str, coefficients: dict, training: dict, owner: str = LAB_OWNER) -> str:
        pkg = reg.package(self.signer, version, coefficients, training=training)
        registered = self.registry.register(pkg)
        state = self._state()
        state[registered] = {"owner": owner, "approved_by": None, "approved_on": None, "review_due": None}
        self._save(state)
        return registered

    def approve(self, version: str, approver: str, today: date, reason: str) -> dict:
        state = self._state()
        record = state.get(version)
        if record is None:
            raise reg.Rejected("unregistered", version)
        if approver == record["owner"]:
            self.registry.record("approval_refused", version, reason="segregation_of_duties")
            raise reg.Rejected("segregation_of_duties", approver)
        if not reason or len(reason) < 20:
            raise reg.Rejected("approval_reason_required")
        record.update(approved_by=approver, approved_on=today.isoformat(),
                      review_due=(today + timedelta(days=self.review_days)).isoformat())
        state[version] = record
        self._save(state)
        self.registry.record("human_approval", version, approver=approver, reason=reason, review_due=record["review_due"])
        return record

    def promote(self, decision: dict, today: date) -> str | None:
        """Gate (technical) AND a current human approval (governance) are both required."""
        version = decision["version"]
        record = self._state().get(version) or {}
        if not record.get("approved_by"):
            self.registry.record("promotion_refused", version, reasons=["no_human_approval"])
            raise reg.Rejected("no_human_approval", version)
        if date.fromisoformat(record["review_due"]) < today:
            self.registry.record("promotion_refused", version, reasons=["review_overdue"])
            raise reg.Rejected("review_overdue", record["review_due"])
        return self.registry.promote(decision)

    def rollback(self, reason: str, today: date) -> str:
        """Allowed with an overdue review, but only to a version that was human-approved before."""
        history = [e for e in self.registry._entries() if e["event"] in ("promoted", "rolled_back")]
        target = history[-1]["detail"].get("previous") if history else None
        if not target or not (self._state().get(target) or {}).get("approved_by"):
            self.registry.record("rollback_refused", target, reason="target_not_authorised")
            raise reg.Rejected("rollback_target_not_authorised", str(target))
        return self.registry.rollback(reason)


def riskcredit_refusal(champion, signer: reg.Signer, root: Path) -> dict:
    """Try to package the public champion into the lab registry: it must be refused, card untouched."""
    registry = reg.Registry(root, trusted=[signer])
    before = champion.approval_status
    artifact_like = {name: 0.0 for name in reg.TERMS}
    pkg = reg.package(signer, "9.9.9", artifact_like, model=champion.card["model_name"])
    try:
        registry.register(pkg)
        refused = None
    except reg.Rejected as exc:
        refused = exc.reason
    return {"refused_reason": refused, "approval_status_before": before, "approval_status_after": champion.approval_status,
            "registered_versions": registry.versions(), "audit_entries": registry.verify_chain()}
