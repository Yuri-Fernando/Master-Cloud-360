"""Local serving path of the lab: the real input validators, the registry's champion, contract events.

- Synthetic family: ``scoring_core.validate_records`` (the same validator the serverless lab serves) and
  ``Registry.serve`` (the governed champion), batch size within the validator's limit.
- RiskCredit: Credit Score's own ``FeatureContract``, loaded from its pinned bytes, so a malformed or
  out-of-range request is refused before any score is produced.
Events never carry the raw features; only a pseudonymous id, version, PD with horizon, flags and trace.
"""
from __future__ import annotations

from hashlib import sha256
import json

import numpy as np
import pandas as pd

from cloud360.credit_risk import synthetic as syn
from cloud360.serverless import scoring_core
from contracts.validate import validate

POLICY_VERSION = "lab-cutoff-policy-1"


def contract_from_pin(consumer, schema: dict):
    from cloud360.credit_risk.riskcredit import load_module_from_bytes

    module = load_module_from_bytes("creditscore_contract_pinned", consumer.read("src/mlops/contract.py"))
    return module.FeatureContract(schema), sha256(consumer.read("src/mlops/contract.py")).hexdigest()


def trace_id(request_id: str) -> str:
    return sha256(f"trace:{request_id}".encode()).hexdigest()[:32]


def prediction_event(request_id: str, month: int, version: str, pd_value: float | None, cutoff: float, flags=()):
    if pd_value is None:
        decision = "REJECTED_INVALID_INPUT"
    else:
        decision = "REFUSE_SIMULATED" if pd_value >= cutoff else "APPROVE_SIMULATED"
    event = {"schema": "credit_prediction_event.v1", "request_id": request_id, "event_time": syn.month_label(month),
             "feature_as_of": syn.month_label(month), "model_version": version,
             "pd": 0.0 if pd_value is None else round(float(pd_value), 8), "pd_horizon_months": syn.HORIZON_MONTHS,
             "policy_version": POLICY_VERSION, "decision": decision, "quality_flags": list(flags),
             "trace_id": trace_id(request_id)}
    errors = validate("credit_prediction_event.v1", event)
    if errors:
        raise ValueError(f"prediction event violates its contract: {errors[:2]}")
    return event


def serve_month(governed, frame: pd.DataFrame, month: int, cutoff: float) -> tuple[list[dict], np.ndarray]:
    """Score one month through validator + registry champion; returns events and PDs (NaN if refused)."""
    rows = syn.records(frame)
    pds = np.full(len(rows), np.nan)
    events, version = [], None
    for start in range(0, len(rows), scoring_core.MAX_RECORDS):
        batch = rows[start:start + scoring_core.MAX_RECORDS]
        ids = frame["request_id"].iloc[start:start + len(batch)].tolist()
        try:
            clean = scoring_core.validate_records({"records": batch})
        except ValueError:
            clean = None
        if clean is None:  # refuse the batch, no partial scoring of invalid input
            events += [prediction_event(i, month, version or "unknown", None, cutoff, ["invalid_input"]) for i in ids]
            continue
        version, scores = governed.registry.serve(clean)
        pds[start:start + len(batch)] = scores
        events += [prediction_event(i, month, f"{syn.FAMILY}-{version}", s, cutoff) for i, s in zip(ids, scores)]
    return events, pds


def outcome_events(frame: pd.DataFrame, as_of: int) -> list[dict]:
    status = syn.labels_as_of(frame, as_of)
    out = []
    for (_, row), st in zip(frame.iterrows(), status):
        label = int(row[syn.TARGET]) if st == "MATURED" else (1 if st == "DEFAULTED_EARLY" else None)
        event = {"schema": "credit_outcome_event.v1", "request_id": row["request_id"],
                 "observation_month": syn.month_label(int(row["application_month"])),
                 "event_month": syn.month_label(int(row["event_month"])) if st != "UNKNOWN" and row["event_month"] >= 0 else None,
                 "maturity_month": syn.month_label(int(row["maturity_month"])), "status": st, "label": label,
                 "origin": "synthetic_replay"}
        out.append(event)
    return out


def log_line(event: dict) -> str:
    """What the serving log keeps: the event only (no features, no customer id)."""
    return json.dumps(event, sort_keys=True)
