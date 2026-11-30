"""Local contract adapter for Themis policy decisions."""

from contracts.validate import validate

CONTRACT = "governance_decision.v1"
DECISIONS = ("allow", "allow_with_mitigation", "requires_human_review", "deny")
RISKS = ("low", "medium", "high", "critical")


def decide_policy(evaluate, detections, category, legal_basis, context):
    categories = {category, *(finding.category.value for finding in detections)}
    policies = evaluate(sorted(categories), legal_basis, context)
    statuses = [policy.status.value for policy in policies]
    risks = [policy.risk_level.value for policy in policies]
    if detections or (not policies and categories != {"not_personal"}):
        statuses.append("requires_human_review")
        risks.append("medium")
    return {
        "schema_version": CONTRACT,
        "decision": max(statuses, key=DECISIONS.index, default="allow"),
        "risk_level": max(risks, key=RISKS.index, default="low"),
        "policy_ids": sorted({policy.policy_id for policy in policies}),
        "pii_count": len(detections),
    }


def route_decision(decision, record, consumer):
    """Audit local trusted producer metadata and forward only a fully allowed decision."""
    if validate(CONTRACT, decision):
        raise ValueError("invalid governance decision")
    record(decision.copy())
    if decision["decision"] != "allow" or decision["pii_count"] > 0:
        return False
    consumer(decision.copy())
    return True
