"""P0 corrections for the public RiskCredit champion, measured here (read-only on the pin; patches are separate).

1. target horizon: the card name says 12 months, the target is next month (and the economics block says 12 months);
2. selection vs final test: the champion was chosen on test metrics -> winner's curse, quantified by re-running a
   candidate family with a selection half and a report half of the same test set, and by the correct protocol
   (select on a validation split carved from TRAIN, report once on test);
3. temporal validation: impossible on the UCI snapshot (no origination date) -> shown on the synthetic lab family
   with a concept change, comparing a random split against an out-of-time test with a 12-month embargo;
4. PSI: a random train/test split measures sampling noise; the month columns inside the panel (Apr..Sep 2005) show
   what a temporal comparison looks like;
5. served-artifact hash: the card's ``artifact_sha256`` is the hash of ``model.tar.gz``; the bytes actually served
   (``xgboost-model.json``) are bound to it only if the tar member is identical -> verified without unpickling.
"""
from __future__ import annotations

from hashlib import sha256
import io
import tarfile

import numpy as np
import pandas as pd

from cloud360 import mlops_registry as reg
from cloud360.credit_risk import metrics as m
from cloud360.credit_risk import riskcredit as rc
from cloud360.credit_risk import synthetic as syn


def horizon_audit(champion: rc.Champion) -> dict:
    card = champion.card
    config = champion.producer.read("configs/v3.yaml").decode("utf-8")
    name_says_12m = "12m" in card["model_name"]
    target_next_month = "mês seguinte" in card.get("target", "") or rc.TARGET == "default.payment.next.month"
    economics_12m = "horizonte de 12 meses" in config
    return {"model_name": card["model_name"], "target": card.get("target"), "name_claims_12_months": name_says_12m,
            "target_is_next_month": target_next_month, "economics_block_claims_12_months": economics_12m,
            "inconsistent": name_says_12m and target_next_month,
            "fix": "declare target_horizon_months=1 in the card and rename (consumers must follow); convert either the PD "
                   "(hazard bridge, e.g. 1-(1-p)^12 under constant hazard, an assumption) or the economics to one horizon",
            "consumer_impact": "Credit Score and the Master registry read model_name; renaming needs coordinated change"}


def artifact_hash_audit(champion: rc.Champion) -> dict:
    files = {}
    for name in ("model.tar.gz", "model.joblib", "xgboost-model.json", "model_card.json"):
        files[name] = sha256(champion.producer.read(f"{rc.CHAMPION_DIR}/{name}")).hexdigest()
    card_hash = champion.card["artifact_sha256"]
    matches = [n for n, h in files.items() if h == card_hash]
    tar_bytes = champion.producer.read(f"{rc.CHAMPION_DIR}/model.tar.gz")
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tar:
        members = tar.getnames()
        member = tar.extractfile("xgboost-model.json").read() if "xgboost-model.json" in members else b""
    served = champion.hashes["served_model_json"]
    return {"card_artifact_sha256_matches": matches, "tar_members": members,
            "tar_member_xgboost_json_sha256": sha256(member).hexdigest() if member else None,
            "served_json_sha256": served, "served_bound_to_card_via_tar": bool(member) and sha256(member).hexdigest() == served,
            "card_lists_served_artifact_hash": "served_artifacts_sha256" in champion.card,
            "pickle_loaded": False,
            "fix": "write served_artifacts_sha256 {file: sha256} into the card at export, and verify it at load time"}


def _candidates(seed: int):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    import xgboost as xgb

    return {"logistic_C0.5": make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=3000)),
            "logistic_C0.01": make_pipeline(StandardScaler(), LogisticRegression(C=0.01, max_iter=3000)),
            "hgb_d3": HistGradientBoostingClassifier(max_depth=3, max_iter=200, learning_rate=0.05, random_state=seed),
            "hgb_d6": HistGradientBoostingClassifier(max_depth=6, max_iter=300, learning_rate=0.05, random_state=seed),
            "xgb_d4": xgb.XGBClassifier(n_estimators=400, learning_rate=0.03, max_depth=4, subsample=0.8, colsample_bytree=0.8,
                                        eval_metric="logloss", random_state=seed),
            "xgb_d8": xgb.XGBClassifier(n_estimators=300, learning_rate=0.05, max_depth=8, subsample=0.8, colsample_bytree=0.8,
                                        eval_metric="logloss", random_state=seed)}


def winner_curse(champion: rc.Champion, train: pd.DataFrame, test: pd.DataFrame, seed: int = 0, repeats: int = 30) -> dict:
    from sklearn.model_selection import train_test_split

    Xtr, ytr = champion.frame(train), train[rc.TARGET].to_numpy()
    Xte, yte = champion.frame(test), test[rc.TARGET].to_numpy()
    preds = {}
    for name, model in _candidates(seed).items():
        model.fit(Xtr, ytr)
        preds[name] = model.predict_proba(Xte)[:, 1]
    full_test_auc = {n: m.auc(yte, p) for n, p in preds.items()}
    rows = []
    for r in range(repeats):
        sel, rep = train_test_split(np.arange(len(yte)), test_size=0.5, stratify=yte, random_state=seed + r)
        sel_auc = {n: m.auc(yte[sel], p[sel]) for n, p in preds.items()}
        winner = max(sel_auc, key=sel_auc.get)
        rows.append({"winner": winner, "selection_auc": sel_auc[winner], "report_auc": m.auc(yte[rep], preds[winner][rep])})
    optimism = np.array([r["selection_auc"] - r["report_auc"] for r in rows])
    # correct protocol: select on a validation split carved from TRAIN, refit the winner on all train, report once
    fit_idx, val_idx = train_test_split(np.arange(len(ytr)), test_size=0.25, stratify=ytr, random_state=seed)
    val_auc = {}
    for name, model in _candidates(seed).items():
        model.fit(Xtr.iloc[fit_idx], ytr[fit_idx])
        val_auc[name] = m.auc(ytr[val_idx], model.predict_proba(Xtr.iloc[val_idx])[:, 1])
    chosen = max(val_auc, key=val_auc.get)
    return {"candidates": list(preds), "full_test_auc": full_test_auc, "repeats": repeats,
            "winners": {w: sum(r["winner"] == w for r in rows) for w in sorted({r["winner"] for r in rows})},
            "optimism_mean": float(optimism.mean()), "optimism_p95": float(np.quantile(optimism, 0.95)),
            "optimism_positive_share": float((optimism > 0).mean()),
            "correct_protocol": {"selected_on_validation": chosen, "validation_auc": val_auc[chosen],
                                 "reported_test_auc_once": full_test_auc[chosen], "validation_table": val_auc},
            "champion_reported_test_auc": champion.reported["test"].get("auc")}


def psi_random_vs_panel(raw: pd.DataFrame, train: pd.DataFrame, test: pd.DataFrame) -> dict:
    random_split = {c: m.psi(train[c], test[c])["psi"] for c in ("LIMIT_BAL", "BILL_AMT1", "PAY_AMT1", "AGE")}
    random_split["PAY_0"] = m.psi_categorical(train["PAY_0"], test["PAY_0"])["psi"]
    panel = {"BILL_AMT6(abr)->BILL_AMT1(set)": m.psi(raw["BILL_AMT6"], raw["BILL_AMT1"])["psi"],
             "PAY_AMT6(abr)->PAY_AMT1(set)": m.psi(raw["PAY_AMT6"], raw["PAY_AMT1"])["psi"],
             "PAY_6(abr)->PAY_0(set)": m.psi_categorical(raw["PAY_6"], raw["PAY_0"])["psi"]}
    return {"random_train_test": random_split, "within_panel_months": panel,
            "reading": "random-split PSI is sampling noise (same population); the month columns of the same clients drift "
                       "more, but they are the same people six months apart, not new cohorts: still not a true OOT"}


def temporal_validation_synthetic(seed: int = 2026, rows: int = 1500) -> dict:
    """Concept change at month 12 (utilization weight x2.5, base rate up). Random split vs OOT with embargo."""
    truth_new = dict(reg.TRUTH)
    truth_new["utilization"] = reg.TRUTH["utilization"] * 2.5
    changed = syn.Regime(truth=truth_new, intercept_add=0.4)
    frame = syn.history(range(0, 24), rows, seed, regime_for=lambda month: changed if month >= 12 else syn.Regime())
    pool = frame[frame["application_month"] <= 17]
    rng = np.random.default_rng(seed)
    mask = rng.random(len(pool)) < 0.7
    fit = lambda f: reg.fit(list(zip(syn.records(f), f[syn.TARGET].tolist())))
    def score(coef, f):
        p = syn.champion_pd(f, coef)
        y = f[syn.TARGET].to_numpy(float)
        return {"auc": m.auc(y, p), "o_e": m.observed_expected(y, p), "n": int(len(f))}
    random_coef = fit(pool[mask])
    train_oot = frame[frame["application_month"] <= 5]  # cohorts whose 12-month labels are mature at month 17
    oot = frame[frame["application_month"] >= 18]
    oot_coef = fit(train_oot)
    return {"design": "deploy at month 18; labels need 12 months to mature -> train on cohorts 0-5, embargo 6-17, test 18-23",
            "random_split_on_months_0_17": score(random_coef, pool[~mask]),
            "random_split_model_on_oot": score(random_coef, oot),
            "oot_with_embargo": score(oot_coef, oot),
            "reading": "the random split mixes pre- and post-change cohorts and labels not yet mature at decision time; "
                       "it reports a number nobody could have had when deciding"}


def run(seed: int = 0) -> dict:
    champion = rc.Champion()
    raw, meta = rc.dataset(champion.producer, champion.card)
    train, test, split = rc.v3_split(raw, champion.producer)
    out = {"pin": champion.producer.pin, "approval_status": champion.approval_status, "split": split,
           "horizon": horizon_audit(champion), "artifact_hash": artifact_hash_audit(champion),
           "winner_curse": winner_curse(champion, train, test, seed), "psi": psi_random_vs_panel(raw, train, test),
           "temporal": temporal_validation_synthetic()}
    t = out["temporal"]
    out["checks"] = {
        "horizon_inconsistency_found": out["horizon"]["inconsistent"],
        "card_hash_is_tarball": out["artifact_hash"]["card_artifact_sha256_matches"] == ["model.tar.gz"],
        "served_json_bound_via_tar": out["artifact_hash"]["served_bound_to_card_via_tar"],
        "winner_curse_measured": out["winner_curse"]["repeats"] == 30,
        "random_split_psi_is_noise": max(out["psi"]["random_train_test"].values()) < 0.01,
        "approval_untouched": champion.approval_status == "PendingManualApproval"}
    # hypotheses are reported with their outcome; they do not gate ``ok`` (a refuted hypothesis is a result)
    auc_overstated = t["random_split_on_months_0_17"]["auc"] > t["random_split_model_on_oot"]["auc"]
    oe_gap = abs(t["random_split_model_on_oot"]["o_e"] - t["random_split_on_months_0_17"]["o_e"])
    t7 = out["temporal_confirmation_seed7"] = temporal_validation_synthetic(seed=7)
    oe_gap7 = abs(t7["random_split_model_on_oot"]["o_e"] - t7["random_split_on_months_0_17"]["o_e"])
    out["hypotheses"] = {
        "H1_preregistered_random_split_overstates_oot_auc": {"supported": auc_overstated, "status": "SUPPORTED" if auc_overstated else "REFUTED",
                                                             "note": "the change multiplies the utilization weight, which makes ranking easier after it"},
        "H2_post_hoc_random_split_misstates_oot_calibration": {
            "supported": oe_gap > 0.15 and oe_gap7 > 0.15, "o_e_gap_seed2026": oe_gap, "o_e_gap_seed7": oe_gap7,
            "status": "POST_HOC, formulated after H1 failed; " + ("confirmed on independent seed 7" if oe_gap7 > 0.15 else "NOT confirmed on seed 7")},
        "H3_winner_curse_inflates_selected_auc": {"supported": out["winner_curse"]["optimism_mean"] > 0,
                                                  "optimism_mean": out["winner_curse"]["optimism_mean"],
                                                  "note": "close candidates: mean optimism is small; the spread (p95) is the risk"}}
    out["ok"] = all(out["checks"].values())
    return out
