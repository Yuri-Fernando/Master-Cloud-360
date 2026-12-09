"""Monitoring windows with label maturity, data quality, stability, performance and a suggested action.

P(X) (data drift), P(score) (prediction drift), P(Y) (target drift) and P(Y|X) (concept drift) are
different questions. PSI answers the first two; only matured labels answer the last two. A window whose
labels have not matured reports performance as NOT_YET_MATURED instead of a number.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from cloud360.credit_risk import metrics as m
from cloud360.credit_risk import synthetic as syn

POLICY_PATH = Path(__file__).with_name("MODEL_MONITORING_POLICY.yaml")


def load_policy(path: Path = POLICY_PATH) -> dict:
    policy = yaml.safe_load(path.read_text(encoding="utf-8"))
    if policy.get("version") != 1 or policy.get("horizon_months") != syn.HORIZON_MONTHS:
        raise ValueError("monitoring policy version or horizon does not match the lab family")
    return policy


def data_quality(frame: pd.DataFrame, policy: dict) -> dict:
    dq = policy["data_quality"]
    rows = {}
    for name in syn.FEATURES:
        values = pd.to_numeric(frame[name], errors="coerce")
        low, high = syn.scoring_core.FEATURES[name]
        rows[name] = {"missing_share": float(values.isna().mean()),
                      "out_of_range_share": float(((values < low) | (values > high)).mean())}
    duplicated = float(frame["request_id"].duplicated().mean()) if "request_id" in frame else 0.0
    failing = [n for n, r in rows.items() if r["missing_share"] > dq["max_missing_share"]
               or r["out_of_range_share"] > dq["max_out_of_range_share"]]
    return {"features": rows, "duplicated_request_share": duplicated, "failing": failing,
            "status": "FAIL" if failing or duplicated else "OK", "judged": len(frame) >= dq["min_rows"]}


def stability(reference: pd.DataFrame, current: pd.DataFrame, ref_score, cur_score, policy: dict) -> dict:
    st = policy["stability"]
    features = {}
    for name in syn.FEATURES:
        out = m.psi(reference[name], current[name], bins=st["bins"], min_n=st["min_n"])
        features[name] = {"psi": out["psi"], "reliable": out["reliable"],
                          "level": m.psi_level(out["psi"], st["psi_warn"], st["psi_alert"])}
    score = m.psi(ref_score, cur_score, bins=st["bins"], min_n=st["min_n"])
    worst = max(features.values(), key=lambda r: r["psi"])
    return {"features": features, "score_psi": score["psi"],
            "score_level": m.psi_level(score["psi"], st["psi_warn"], st["psi_alert"]),
            "max_feature_psi": worst["psi"], "level": m.psi_level(max(worst["psi"], score["psi"]), st["psi_warn"], st["psi_alert"])}


def performance(frame: pd.DataFrame, pd_values: np.ndarray, as_of: int, policy: dict, reference: dict | None) -> dict:
    perf = policy["performance"]
    status = syn.labels_as_of(frame, as_of)
    coverage = float((status == "MATURED").mean())
    out = {"maturity_coverage": coverage, "matured": int((status == "MATURED").sum()),
           "defaulted_early": int((status == "DEFAULTED_EARLY").sum()), "unknown": int((status == "UNKNOWN").sum())}
    if coverage < perf["min_maturity_coverage"]:
        return {**out, "status": "NOT_YET_MATURED",
                "note": "labels not mature: AUC/KS/Brier/O-E not computed; early defaults are not a bad rate"}
    mask = (status == "MATURED").to_numpy()
    y, p = frame.loc[mask, syn.TARGET].to_numpy(float), pd_values[mask]
    if y.sum() < perf["min_matured_bads"] or y.sum() == len(y):
        return {**out, "status": "INSUFFICIENT_EVENTS", "bads": int(y.sum())}
    metrics = {**m.discrimination(y, p), **m.calibration(y, p)}
    metrics["auc_ci95"] = m.bootstrap_ci(y, p, m.auc, 200, 0)
    reasons = []
    if metrics["auc"] < perf["auc_floor"]:
        reasons.append("auc_below_floor")
    if reference and metrics["auc"] < reference["auc"] - perf["max_auc_drop"]:
        reasons.append("auc_drop")
    low, high = perf["o_e_band"]
    if not low <= metrics["o_e"] <= high:
        reasons.append("o_e_out_of_band")
    if metrics["ece"] > perf["max_ece"]:
        reasons.append("ece_above_max")
    return {**out, "status": "ALERT" if reasons else "OK", "reasons": reasons, "metrics": metrics}


def suggested_action(dq: dict, st: dict, perf: dict, policy: dict) -> str:
    actions = policy["governance"]["actions"]
    if dq["status"] == "FAIL":
        return actions["data_quality"]
    reasons = perf.get("reasons", [])
    if any(r in reasons for r in ("auc_below_floor", "auc_drop")):
        return actions["discrimination"]
    if any(r in reasons for r in ("o_e_out_of_band", "ece_above_max")):
        return actions["calibration_only"]
    if st["level"] != "OK":
        return actions["stability_only"]
    return "none"


def window(reference: pd.DataFrame, current: pd.DataFrame, as_of: int, policy: dict, score=syn.champion_pd,
           reference_perf: dict | None = None, model_version: str = "lab-scorecard-1.0.0") -> dict:
    """One credit_monitoring_window.v1 record."""
    ref_score, cur_score = score(reference), score(current)
    dq = data_quality(current, policy)
    st = stability(reference, current, ref_score, cur_score, policy)
    perf = performance(current, cur_score, as_of, policy, reference_perf)
    return {"schema": "credit_monitoring_window.v1", "model_version": model_version,
            "reference_months": sorted(map(int, reference["application_month"].unique())),
            "current_months": sorted(map(int, current["application_month"].unique())), "as_of_month": as_of,
            "n": int(len(current)), "approval_rate_at_cutoff": None, "mean_pd": float(np.mean(cur_score)),
            "data_quality": dq, "stability": st, "performance": perf,
            "action": suggested_action(dq, st, perf, policy), "policy_version": policy["version"]}
