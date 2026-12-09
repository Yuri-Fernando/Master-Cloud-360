"""Bridge: the lakehouse Gold export feeds the Credit Risk Lifecycle Lab (one flow, no second registry).

Fontes -> ingestão -> Bronze -> Silver -> Gold (medallion, Spark/Delta)  ==>  this module:
  feature contract + data quality -> serving through the governed registry (validator + champion)
  -> serving/batch parity -> exact linear SHAP -> monitoring window (PSI, maturity) -> injected drift window
  -> expected loss in the model's own 12-month horizon -> revalidation ticket -> challenger refit on lake data
  -> gate + independent approval -> promotion -> rollback -> RiskCredit refused (stays PendingManualApproval).

Every component is the existing one (cloud360.credit_risk.*, cloud360.mlops_registry); the lake only replaces the
in-memory synthetic frame with the Gold table produced by Spark. Monetary assumptions are the same illustrative
ones as E09 (LGD 60%, EAD 10,000 x (1 + utilization)).
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd

from cloud360 import mlops_registry as reg
from cloud360.credit_risk import financial as fin
from cloud360.credit_risk import governance as gov
from cloud360.credit_risk import metrics as m
from cloud360.credit_risk import monitoring as mon
from cloud360.credit_risk import serving as srv
from cloud360.credit_risk import synthetic as syn

GOLD_COLUMNS = ["request_id", "customer_id", "applied_at", "group", *syn.FEATURES, syn.TARGET, "maturity_month"]
LGD = 0.60
TODAY = date(2027, 1, 15)
CUTOFF = 0.25


def load_gold(export_dir: Path, outcomes_csv: Path) -> tuple[pd.DataFrame, dict]:
    """Gold parquet + the outcome table (event month) -> the lab's frame shape. Contract violations raise."""
    gold = pd.read_parquet(export_dir)
    missing = [c for c in GOLD_COLUMNS if c not in gold.columns]
    if missing:
        raise ValueError(f"gold contract: missing columns {missing}")
    outcomes = pd.read_csv(outcomes_csv, usecols=["request_id", "event_month", "application_month"])
    frame = gold.merge(outcomes, on="request_id", how="left", validate="one_to_one")
    contract = {"rows": int(len(frame)), "columns_ok": True,
                "outcome_join_coverage": float(frame["event_month"].notna().mean()),
                "maturity_consistent": bool((frame["maturity_month"] == frame["application_month"] + syn.HORIZON_MONTHS).all()),
                "label_null": int(frame[syn.TARGET].isna().sum()), "duplicated_request_id": int(frame["request_id"].duplicated().sum()),
                "fingerprint": syn.fingerprint(frame)}
    contract["ok"] = (contract["outcome_join_coverage"] == 1.0 and contract["maturity_consistent"]
                      and contract["label_null"] == 0 and contract["duplicated_request_id"] == 0)
    frame["application_month"] = frame["application_month"].astype(int)
    frame["event_month"] = frame["event_month"].astype(int)
    return frame, contract


def linear_shap(coefficients: dict, background: pd.DataFrame, rows: pd.DataFrame) -> tuple[np.ndarray, float]:
    """Exact SHAP of a linear model in log-odds under feature independence: phi_j = w_j (x_j - E[x_j])."""
    w = np.array([coefficients[f] for f in syn.FEATURES])
    mu = background[syn.FEATURES].to_numpy(float).mean(axis=0)
    phi = (rows[syn.FEATURES].to_numpy(float) - mu) * w
    base = float(coefficients["intercept"] + mu @ w)
    return phi, base


def run(export_dir: Path, outcomes_csv: Path, workdir: Path | None = None, seed: int = 2026) -> dict:
    frame, contract = load_gold(export_dir, outcomes_csv)
    if not contract["ok"]:
        return {"ok": False, "contract": contract, "stopped_at": "feature_contract"}
    tmp = tempfile.TemporaryDirectory() if workdir is None else None
    root = Path(tmp.name) if tmp else Path(workdir)
    try:
        policy = mon.load_policy()
        months = sorted(frame["application_month"].unique())
        half = max(1, len(months) // 2)
        reference = frame[frame["application_month"].isin(months[:half])].reset_index(drop=True)
        current = frame[frame["application_month"].isin(months[half:])].reset_index(drop=True)
        as_of = int(frame["maturity_month"].max())
        out: dict = {"contract": contract, "months": {"reference": list(map(int, months[:half])), "current": list(map(int, months[half:])),
                                                      "as_of": as_of}}

        # governed registry with the model in operation (same set-up as the lab's E10)
        signer = reg.Signer()
        g = gov.Governed(root / "registry", signer, policy["governance"]["review_interval_days"])
        holdout = list(zip(syn.records(reference), reference[syn.TARGET].tolist()))
        v1 = g.register("1.0.0", dict(syn.scoring_core.COEFFICIENTS), {"source": "scoring_core.COEFFICIENTS (model in operation)"})
        g.approve(v1, gov.LAB_APPROVER, TODAY - timedelta(days=30), "historical lab approval of the model already in operation")
        g.promote(g.registry.gate(v1, holdout), TODAY - timedelta(days=30))

        # serving: Gold rows through validator + registry champion, events validated against their contract
        events, served = [], np.full(len(frame), np.nan)
        for month in months:
            idx = np.flatnonzero(frame["application_month"].to_numpy() == month)
            ev, pds = srv.serve_month(g, frame.iloc[idx].reset_index(drop=True), int(month), CUTOFF)
            events += ev
            served[idx] = pds
        batch = syn.champion_pd(frame)
        out["serving"] = {"events": len(events), "refused": int(np.isnan(served).sum()),
                          "decisions": {d: sum(e["decision"] == d for e in events) for d in sorted({e["decision"] for e in events})},
                          "served_vs_batch_max_abs": float(np.nanmax(np.abs(served - batch))), "champion": g.registry.champion()}

        # explainability: exact linear SHAP on the served champion
        coef = g.registry.load(g.registry.champion())[0]["coefficients"]
        phi, base = linear_shap(coef, reference, current)
        margin = np.log(batch / (1 - batch))[frame["application_month"].isin(months[half:]).to_numpy()]
        top = int(np.argmax(batch[frame["application_month"].isin(months[half:]).to_numpy()]))
        order = np.argsort(-np.abs(phi[top]))
        out["shap"] = {"method": "exact linear SHAP (log-odds, independent features)", "rows": int(len(phi)),
                       "additivity_max_error": float(np.max(np.abs(phi.sum(axis=1) + base - margin))),
                       "global_mean_abs": {f: round(float(v), 5) for f, v in zip(syn.FEATURES, np.abs(phi).mean(axis=0))},
                       "riskiest_applicant_reasons": [{"feature": syn.FEATURES[j], "phi": round(float(phi[top, j]), 4),
                                                       "value": round(float(current.loc[top, syn.FEATURES[j]]), 4)} for j in order[:3]]}

        # monitoring on lake data (as produced) and on an explicitly injected covariate shift
        ref_perf = mon.performance(reference, syn.champion_pd(reference), as_of, policy, None).get("metrics")
        window = mon.window(reference, current, as_of, policy, reference_perf=ref_perf, model_version=f"{syn.FAMILY}-{v1}")
        shifted = current.copy()
        shifted["utilization"] = np.clip(shifted["utilization"] * 1.35 + 0.05, *syn.scoring_core.FEATURES["utilization"])
        shifted["debt_ratio"] = shifted["debt_ratio"] * 1.4
        stressed = mon.window(reference, shifted, as_of, policy, reference_perf=ref_perf, model_version=f"{syn.FAMILY}-{v1}")
        out["monitoring"] = {"lake_window": {k: window[k] for k in ("n", "mean_pd", "action")} | {
            "max_feature_psi": window["stability"]["max_feature_psi"], "score_psi": window["stability"]["score_psi"],
            "dq": window["data_quality"]["status"], "performance": window["performance"]["status"],
            "auc": (window["performance"].get("metrics") or {}).get("auc")},
            "injected_shift_window": {"injection": "utilization x1.35+0.05, debt_ratio x1.4 (synthetic stress, labelled)",
                                      "max_feature_psi": stressed["stability"]["max_feature_psi"],
                                      "score_psi": stressed["stability"]["score_psi"], "level": stressed["stability"]["level"],
                                      "action": stressed["action"]}}

        # financial impact in the model's own horizon
        ead = lambda f: 10_000 * (1 + f["utilization"].to_numpy(float))
        el_ref = fin.expected_loss(syn.champion_pd(reference), LGD, ead(reference))
        el_cur = fin.expected_loss(syn.champion_pd(current), LGD, ead(current))
        out["financial"] = {"horizon": "12 months (same as the PD)", "assumptions": "LGD 60%, EAD 10,000 x (1+utilization), illustrative",
                            "el_per_contract_reference": float(el_ref.mean()), "el_per_contract_current": float(el_cur.mean()),
                            "el_per_contract_injected_shift": float(fin.expected_loss(syn.champion_pd(shifted), LGD, ead(shifted)).mean()),
                            "decomposition_current_vs_shift": fin.decompose_el_change(syn.champion_pd(current), ead(current),
                                                                                      syn.champion_pd(shifted), ead(shifted), LGD)}

        # governance: alert -> revalidation ticket -> challenger refit on lake data -> gate + approval -> promote -> rollback
        ticket = {"opened_because": stressed["action"], "window": "injected_shift", "auto_retrain": False,
                  "owner": gov.LAB_OWNER, "reviewer": gov.LAB_APPROVER}
        coef_v11 = reg.fit(list(zip(syn.records(reference), reference[syn.TARGET].tolist())))
        v11 = g.register("1.1.0", coef_v11, {"source": "refit on lake Gold reference months", "rows": len(reference),
                                              "gold_fingerprint": contract["fingerprint"]})
        gate_rows = list(zip(syn.records(current), current[syn.TARGET].tolist()))
        decision = g.registry.gate(v11, gate_rows)
        steps = {}
        try:
            g.promote(decision, TODAY)
            steps["promote_without_approval"] = "accepted"
        except reg.Rejected as exc:
            steps["promote_without_approval"] = exc.reason
        g.approve(v11, gov.LAB_APPROVER, TODAY, "independent review of the lake-trained challenger and its gate")
        y_cur = current[syn.TARGET].to_numpy(float)
        steps["challenger_vs_champion_auc"] = m.paired_bootstrap(y_cur, syn.champion_pd(current), syn.champion_pd(current, coef_v11),
                                                                 m.auc, 200, seed)
        steps["gate"] = {"passed": decision["passed"], "reasons": decision["reasons"]}
        if decision["passed"]:
            steps["promoted_previous"] = g.promote(decision, TODAY)
            steps["champion_after_promotion"] = g.registry.champion()
            steps["rollback_to"] = g.rollback("bridge: rollback drill after promotion of the lake-trained challenger", TODAY)
            version, golden = g.registry.serve(reg.GOLDEN)
            expected = [reg.predict(g.registry.load(version)[0]["coefficients"], row) for row in reg.GOLDEN]
            steps["golden_after_rollback_equal"] = golden == expected
        else:
            try:
                g.promote(decision, TODAY)
                steps["refused_promotion"] = "accepted"
            except reg.Rejected as exc:
                steps["refused_promotion"] = exc.reason
            steps["champion_kept"] = g.registry.champion()
        out["governance"] = {"revalidation_ticket": ticket, "steps": steps, "audit_entries_verified": g.registry.verify_chain()}

        # the public RiskCredit champion is refused by the same registry and its card is not touched
        try:
            from cloud360.credit_risk import riskcredit as rc
            refusal = gov.riskcredit_refusal(rc.Champion(), signer, root / "registry-riskcredit-probe")
        except Exception as exc:  # pinned clone missing -> reported, not faked
            refusal = {"refused_reason": None, "error": f"{type(exc).__name__}: {exc}"[:300]}
        out["riskcredit"] = refusal

        rollback_ok = (steps.get("rollback_to") == "1.0.0" and steps.get("golden_after_rollback_equal")) if decision["passed"] \
            else steps.get("refused_promotion") == "gate_failed" or steps.get("champion_kept") == "1.0.0"
        out["checks"] = {
            "feature_contract": contract["ok"],
            "all_rows_served": out["serving"]["refused"] == 0 and out["serving"]["events"] == len(frame),
            "serving_batch_parity": out["serving"]["served_vs_batch_max_abs"] < 1e-9,
            "shap_additive": out["shap"]["additivity_max_error"] < 1e-9,
            "lake_window_judged": window["data_quality"]["status"] == "OK" and window["performance"]["status"] in ("OK", "ALERT"),
            "injected_shift_detected": stressed["stability"]["level"] != "OK" and stressed["action"] != "none",
            "el_rises_under_shift": out["financial"]["el_per_contract_injected_shift"] > out["financial"]["el_per_contract_current"],
            "promotion_needs_approval": steps["promote_without_approval"] == "no_human_approval",
            "promotion_or_refusal_consistent_with_gate": bool(rollback_ok),
            "audit_chain_verified": isinstance(out["governance"]["audit_entries_verified"], int) and out["governance"]["audit_entries_verified"] > 0,
            "riskcredit_refused_and_pending": refusal.get("refused_reason") == "out_of_scope_model"
                                              and refusal.get("approval_status_after") == "PendingManualApproval"}
        out["ok"] = all(out["checks"].values())
        return out
    finally:
        if tmp:
            tmp.cleanup()
