"""Scoring core shared by the lab workload and the serverless adapters (stdlib only).

The model is the fixed synthetic logistic scorecard ``lab-scorecard``; it is not the
RiskCredit champion. This file is copied as-is into function packages, so it must not
import anything outside the standard library.
"""

import json
import math

MODEL_VERSION = "lab-scorecard-1.0.0"
MAX_BODY = 16 * 1024
MAX_RECORDS = 32
COEFFICIENTS = {"intercept": -2.2, "debt_ratio": 3.1, "delinquencies": 0.55,
                "utilization": 1.4, "income_k": -0.012, "tenure_years": -0.08}
FEATURES = {"debt_ratio": (0.0, 5.0), "delinquencies": (0, 50), "utilization": (0.0, 1.5),
            "income_k": (0.0, 2000.0), "tenure_years": (0.0, 60.0)}


def score(record):
    """Return probability of default for one validated record."""
    z = COEFFICIENTS["intercept"] + sum(COEFFICIENTS[name] * record[name] for name in FEATURES)
    return 1.0 / (1.0 + math.exp(-z))


def band(pd):
    for limit, label in ((0.05, "A"), (0.10, "B"), (0.20, "C"), (0.35, "D"), (0.55, "E")):
        if pd < limit:
            return label
    return "F"


def validate_records(payload):
    records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS:
        raise ValueError("records must be a list of 1 to 32 items")
    clean = []
    for record in records:
        if not isinstance(record, dict) or set(record) != set(FEATURES):
            raise ValueError("each record needs exactly the scorecard features")
        row = {}
        for name, (low, high) in FEATURES.items():
            value = record[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise ValueError(f"{name} outside [{low}, {high}]")
            row[name] = float(value)
        clean.append(row)
    return clean


def results(records):
    rows = []
    for record in records:
        pd = round(score(record), 6)
        rows.append({"pd": pd, "risk_band": band(pd)})
    return rows


def predict(method, body):
    """Transport-neutral request handling: returns (status, payload) for one HTTP call."""
    if method != "POST":
        return 405, {"error": "method_not_allowed"}
    if len(body) > MAX_BODY:
        return 413, {"error": "payload_too_large"}
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError):
        return 400, {"error": "invalid_json"}
    try:
        records = validate_records(payload)
    except ValueError as error:
        return 400, {"error": "invalid_records", "detail": str(error)}
    return 200, {"model_version": MODEL_VERSION, "results": results(records)}


def encode(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
