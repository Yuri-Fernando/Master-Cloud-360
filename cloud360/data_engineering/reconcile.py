"""Host-side check of Gold against the oracle (the synthetic truth the sources were decomposed from)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from cloud360.credit_risk import synthetic

TOLERANCE = {"debt_ratio": 1e-5, "income_k": 1e-4, "utilization": 1e-6, "tenure_years": 1e-6, "delinquencies": 0.0}


def gold_vs_oracle(work: Path) -> dict:
    gold = pd.read_parquet(work / "export" / "gold_credit_features")
    oracle = pd.read_parquet(work / "oracle.parquet")
    invalid = set(json.loads((work / "invalid_ids.json").read_text()))
    expected = oracle[~oracle["request_id"].isin(invalid)]
    merged = expected.merge(gold, on="request_id", suffixes=("_true", "_gold"), how="left", indicator=True)
    out = {"oracle_rows": len(oracle), "quarantined_by_design": len(invalid), "expected_in_gold": len(expected),
           "gold_rows": len(gold), "missing_in_gold": int((merged["_merge"] != "both").sum()),
           "unexpected_in_gold": int((~gold["request_id"].isin(expected["request_id"])).sum()), "features": {}}
    ok = out["missing_in_gold"] == 0 and out["unexpected_in_gold"] == 0
    for name in synthetic.FEATURES:
        err = (merged[f"{name}_gold"].astype(float) - merged[f"{name}_true"].astype(float)).abs()
        tol = TOLERANCE[name]
        bad = int((err > tol).sum())
        out["features"][name] = {"max_abs_error": float(err.max()), "tolerance": tol, "rows_over_tolerance": bad}
        ok = ok and bad == 0
    label_err = int((merged[f"{synthetic.TARGET}_gold"] != merged[f"{synthetic.TARGET}_true"]).sum())
    out["label_mismatches"] = label_err
    out["ok"] = bool(ok and label_err == 0)
    out["note"] = ("debt_ratio/income_k tolerances come from rounding BRL amounts to cents at the source; "
                   "delinquencies must match exactly")
    return out
