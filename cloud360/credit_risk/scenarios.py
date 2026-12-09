"""Experiment matrix E00-E13 of the Credit Risk Lifecycle Lab (TXT §17). Every number is measured here.

Two subjects, never mixed:
- the public RiskCredit champion (UCI Taiwan 2005, next-month PD), evaluated OFFLINE only;
- the synthetic ``lab-scorecard`` family (12-month PD), the only one that is served, registered,
  approved by a declared lab identity, promoted and rolled back.
"""
from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
import importlib.util
import json
import time

import numpy as np
import pandas as pd

from cloud360 import mlops_registry as reg
from cloud360.credit_risk import explain as ex
from cloud360.credit_risk import financial as fin
from cloud360.credit_risk import governance as gov
from cloud360.credit_risk import metrics as m
from cloud360.credit_risk import monitoring as mon
from cloud360.credit_risk import riskcredit as rc
from cloud360.credit_risk import serving as srv
from cloud360.credit_risk import synthetic as syn
from contracts.validate import validate

SEED = 2026
ROWS = 2000
CUTOFF = 0.25
REF_MONTHS = range(0, 6)
LAB_TODAY = date(2027, 1, 15)
REQUIRED_MODULES = ("numpy", "pandas", "scipy", "sklearn", "xgboost", "shap", "yaml", "cryptography", "matplotlib")


def jsonable(value):
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if isinstance(value, (np.floating, float)):
        v = float(value)
        return None if np.isnan(v) or np.isinf(v) else round(v, 6)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.ndarray):
        return jsonable(value.tolist())
    return value


def digest(obj) -> str:
    return sha256(json.dumps(jsonable(obj), sort_keys=True).encode()).hexdigest()


class Lab:
    def __init__(self, workdir, plots_dir=None, shap_rows: int = 1500):
        self.workdir, self.plots_dir, self.shap_rows = workdir, plots_dir, shap_rows
        self.results, self.events, self.windows = [], [], []
        self.policy = mon.load_policy()
        self.champion = rc.Champion()
        self.uci, self.uci_meta = rc.dataset(self.champion.producer, self.champion.card)
        self.train, self.test, self.split = rc.v3_split(self.uci, self.champion.producer)
        self.reference = syn.history(REF_MONTHS, ROWS, SEED)
        self.signer = reg.Signer()
        self.governed = gov.Governed(workdir / "registry", self.signer, self.policy["governance"]["review_interval_days"])
        self.explainer = None

    # ------------------------------------------------------------------ helpers
    def record(self, sid, title, *, hypothesis, intervention, baseline, sample, expected, obtained, conclusion,
               limitations, status, seed=SEED, model_version, dataset):
        row = {"id": sid, "title": title, "seed": seed, "model_version": model_version, "dataset": dataset,
               "hypothesis": hypothesis, "intervention": intervention, "baseline": baseline, "sample": sample,
               "expected": expected, "obtained": jsonable(obtained), "conclusion": conclusion,
               "limitations": limitations, "status": status}
        row["result_sha256"] = digest(row["obtained"])
        self.results.append(row)
        print(f"[{status}] {sid} {title}", flush=True)
        return row

    def synthetic_meta(self, frame, regime="base"):
        return {"origin": "synthetic (cloud360.credit_risk.synthetic)", "regime": regime, "rows": int(len(frame)),
                "months": [int(frame.application_month.min()), int(frame.application_month.max())],
                "sha256": syn.fingerprint(frame), "target": syn.TARGET_DEFINITION}

    def uci_dataset(self, rows):
        return {"origin": self.uci_meta["source"], "cleaned_frame_hash": self.uci_meta["cleaned_frame_hash"],
                "file_sha256": self.uci_meta["file_sha256"], "rows": int(rows), "split": self.split}

    def ensure_explainer(self):
        if self.explainer is None:
            self.explainer = ex.Explainer(self.champion, self.train, size=100, seed=SEED)
        return self.explainer

    # ------------------------------------------------------------------ lab champion lifecycle setup
    def setup_registry(self):
        g = self.governed
        holdout = list(zip(syn.records(syn.history(range(6, 8), ROWS, SEED + 1)),
                           syn.history(range(6, 8), ROWS, SEED + 1)[syn.TARGET].tolist()))
        self.holdout = holdout
        v1 = g.register("1.0.0", dict(syn.scoring_core.COEFFICIENTS), {"source": "scoring_core.COEFFICIENTS (model in operation)"})
        g.approve(v1, gov.LAB_APPROVER, LAB_TODAY - timedelta(days=30), "historical lab approval of the model already in operation")
        g.promote(g.registry.gate(v1, holdout), LAB_TODAY - timedelta(days=30))
        return v1

    # ------------------------------------------------------------------ E00
    def e00_baseline(self):
        c = self.champion
        parity = c.golden_parity()
        ev = rc.evaluate(c, self.test, SEED)
        E = self.ensure_explainer()
        sample = self.test.sample(n=min(self.shap_rows, len(self.test)), random_state=SEED)
        shap_out = E.explain(sample)
        self.shap_reference = (sample, shap_out)
        audit = rc.selection_audit(c)
        export = {name: sha256(c.producer.read(f"{rc.CHAMPION_DIR}/{name}")).hexdigest()
                  for name in ("model.tar.gz", "model_card.json", "feature_schema.json", "metrics.json",
                               "reference_profile.json", "golden_samples.json")}
        card_match = export["model.tar.gz"] == c.card["artifact_sha256"]
        # synthetic family: model in operation, stable replay
        cur = syn.history(range(8, 11), ROWS, SEED + 2)
        w = mon.window(self.reference, cur, 40, self.policy)
        self.windows.append(w)
        max_delta = max(v["abs_delta"] for v in ev["comparison"].values())
        ok = parity["passed"] and max_delta < 1e-6 and shap_out["additivity_max_abs_error"] < 1e-4 and card_match \
            and w["stability"]["level"] == "OK"
        perf = w["performance"].get("metrics", {})
        findings = []
        if audit["champion_selected_on_test_metrics"]:
            findings.append("RiskCredit champion chosen on test metrics: reported test numbers are optimistic")
        if c.card["model_name"].endswith("12m") and "mês seguinte" in c.card["target"]:
            findings.append("model name says 12m but target is next-month default")
        if w["performance"].get("reasons"):
            findings.append(f"lab v1.0.0 calibration: {w['performance']['reasons']}")
        return self.record(
            "E00", "Baseline congelado: paridade, reprodução de métricas, SHAP e export",
            hypothesis="O champion congelado reproduz exatamente o que foi reportado e a operação sintética está estável.",
            intervention="nenhuma", baseline="metrics.json do RiskCredit no pin; janela de referência meses 0-5",
            sample=f"UCI teste {len(self.test)} linhas; SHAP {len(sample)}; sintético {len(cur)} linhas",
            expected="deltas ~0, aditividade ~0, PSI baixo",
            obtained={"golden_parity": parity, "reproduced_vs_reported": ev["comparison"], "ci95": ev["ci95"],
                      "shap_additivity_max_abs_error": shap_out["additivity_max_abs_error"],
                      "shap_base_logodds": E.base_value, "sigmoid_of_base": float(ex.sigmoid(E.base_value)),
                      "mean_pd_explained": float(shap_out["pd"].mean()), "export_sha256": export,
                      "card_artifact_sha256_matches_tar": card_match, "selection_audit": audit,
                      "approval_status": c.approval_status,
                      "synthetic_window": {"score_psi": w["stability"]["score_psi"], "max_feature_psi": w["stability"]["max_feature_psi"],
                                           "performance": {k: perf.get(k) for k in ("auc", "ks", "brier", "ece", "o_e", "bad_rate")}},
                      "findings": findings},
            conclusion=("Métricas reportadas reproduzidas com |Δ| < 1e-6 e paridade golden aprovada; os achados são de desenho/narrativa, não de execução."
                        if ok else "Baseline não reproduzido: investigar antes de qualquer cenário."),
            limitations=["teste UCI usado também na seleção do champion (sem holdout intocado)",
                         "UCI é transversal: não há OOT verdadeiro"],
            status=("PASS_WITH_FINDINGS" if findings else "PASS") if ok else "FAIL",
            model_version=f"riskcredit {c.model_version} + {syn.FAMILY}-1.0.0",
            dataset={"uci": self.uci_dataset(len(self.test)), "synthetic": self.synthetic_meta(cur)})

    # ------------------------------------------------------------------ E01 / E02 / E03
    def _ops(self, months, regime, as_of=40, seed=SEED + 3):
        cur = syn.history(months, ROWS, seed, lambda mo: regime)
        base = syn.history(months, ROWS, seed)  # same months, base regime: counterfactual
        w, wb = mon.window(self.reference, cur, as_of, self.policy), mon.window(self.reference, base, as_of, self.policy)
        self.windows.append(w)
        return cur, w, wb

    def e01_covariate(self):
        regime = syn.Regime(shift={"utilization": (1.0, 0.15), "debt_ratio": (1.3, 0.0)})
        cur, w, wb = self._ops(range(12, 15), regime)
        pm, pb = w["performance"]["metrics"], wb["performance"]["metrics"]
        psi_alert = w["stability"]["level"] in ("WARN", "ALERT")
        auc_change = pm["auc"] - pb["auc"]
        return self.record(
            "E01", "Covariate drift sem mudança condicional",
            hypothesis="P(X) muda e P(Y|X) não: PSI alerta, mas o ranking não precisa piorar.",
            intervention="utilization +0,15 e debt_ratio x1,3 nos meses 12-14; verdade do gerador inalterada",
            baseline="mesmos meses sem shift (contrafactual)", sample=f"{len(cur)} contratos, labels maduros",
            expected="PSI de features e score em alerta; AUC parecida; taxa de maus maior por composição",
            obtained={"feature_psi": {k: v["psi"] for k, v in w["stability"]["features"].items()},
                      "score_psi": w["stability"]["score_psi"], "level": w["stability"]["level"],
                      "auc_shift": pm["auc"], "auc_counterfactual": pb["auc"], "auc_change": auc_change,
                      "bad_rate_shift": pm["bad_rate"], "bad_rate_counterfactual": pb["bad_rate"],
                      "o_e_shift": pm["o_e"], "o_e_counterfactual": pb["o_e"], "action": w["action"]},
            conclusion=("PSI alertou e a AUC não caiu: alerta de estabilidade é motivo para investigar população e "
                        "política, não para retreinar." if psi_alert and auc_change > -0.02 else
                        "Resultado diferente do esperado; ver números."),
            limitations=["shift sintético e controlado; na prática composição e conceito costumam vir juntos"],
            status="PASS" if psi_alert and auc_change > -0.02 else "FAIL",
            model_version=f"{syn.FAMILY}-1.0.0", dataset=self.synthetic_meta(cur, "covariate_shift"))

    def _same_prevalence_truth(self, truth, target_rate):
        probe = syn.history(range(30, 32), ROWS, SEED + 9)
        lo, hi = -10.0, 5.0
        for _ in range(60):
            mid = (lo + hi) / 2
            rate = (1 / (1 + np.exp(-syn.logit_truth({**truth, "intercept": mid}, probe)))).mean()
            lo, hi = (mid, hi) if rate < target_rate else (lo, mid)
        return {**truth, "intercept": (lo + hi) / 2}

    def e02_concept(self):
        ref_rate = float(self.reference[syn.TARGET].mean())
        truth = self._same_prevalence_truth({**reg.TRUTH, "utilization": 0.3, "debt_ratio": 0.8, "delinquencies": 1.4},
                                            ref_rate)
        cur, w, wb = self._ops(range(12, 15), syn.Regime(truth=truth))
        pm, pb = w["performance"]["metrics"], wb["performance"]["metrics"]
        psi_quiet = w["stability"]["level"] == "OK"
        degraded = pm["auc"] < pb["auc"] - 0.02
        return self.record(
            "E02", "Concept drift controlado (P(Y|X) muda, P(X) e prevalência mantidas)",
            hypothesis="Com P(X) igual, o PSI não vê nada; só labels maduros mostram a perda de discriminação.",
            intervention="coeficientes verdadeiros: utilization 2,3->0,3, debt_ratio 2,2->0,8, delinquencies 0,75->1,4; "
                         "intercepto resolvido para manter a taxa de maus da referência",
            baseline="mesmos meses no regime base", sample=f"{len(cur)} contratos maduros",
            expected="PSI ~0; AUC e calibração piores com labels maduros",
            obtained={"score_psi": w["stability"]["score_psi"], "max_feature_psi": w["stability"]["max_feature_psi"],
                      "auc_concept": pm["auc"], "auc_base": pb["auc"], "ks_concept": pm["ks"], "ks_base": pb["ks"],
                      "ece_concept": pm["ece"], "ece_base": pb["ece"], "bad_rate_concept": pm["bad_rate"],
                      "bad_rate_base": pb["bad_rate"], "reference_bad_rate": ref_rate, "truth_used": truth,
                      "action": w["action"]},
            conclusion=("PSI ficou verde enquanto a AUC caiu: estabilidade de população não prova estabilidade do modelo."
                        if psi_quiet and degraded else "Resultado diferente do esperado; ver números."),
            limitations=["mudança abrupta e grande para ficar visível com 6 mil contratos"],
            status="PASS" if psi_quiet and degraded else "FAIL",
            model_version=f"{syn.FAMILY}-1.0.0", dataset=self.synthetic_meta(cur, "concept_shift"))

    def e03_calibration(self):
        regime = syn.Regime(intercept_add=0.7)
        fit_cohort = syn.history(range(12, 13), ROWS * 2, SEED + 4, lambda mo: regime)
        eval_cohort = syn.history(range(13, 14), ROWS * 2, SEED + 5, lambda mo: regime)
        y_fit, y_ev = fit_cohort[syn.TARGET].to_numpy(float), eval_cohort[syn.TARGET].to_numpy(float)
        p_fit, p_ev = syn.champion_pd(fit_cohort), syn.champion_pd(eval_cohort)
        line = m.calibration_line(y_fit, p_fit)  # Platt on the champion's logit, fitted on the EARLIER cohort
        logit_ev = np.log(p_ev / (1 - p_ev))
        p_recal = 1 / (1 + np.exp(-(line["intercept"] + line["slope"] * logit_ev)))
        retrained = reg.fit(list(zip(syn.records(fit_cohort), y_fit.astype(int).tolist())))
        p_retrain = syn.champion_pd(eval_cohort, retrained)
        rows = {}
        for name, p in (("keep", p_ev), ("recalibrate", p_recal), ("retrain", p_retrain)):
            rows[name] = {**m.discrimination(y_ev, p), **m.calibration(y_ev, p)}
        same_rank = abs(rows["keep"]["auc"] - rows["recalibrate"]["auc"]) < 1e-9
        better = rows["recalibrate"]["ece"] < rows["keep"]["ece"] and rows["recalibrate"]["brier"] < rows["keep"]["brier"]
        return self.record(
            "E03", "Calibração: nível muda, ranking não",
            hypothesis="Mudança de taxa-base estraga a calibração sem tocar o ranking; recalibrar em coorte separada resolve.",
            intervention="intercepto verdadeiro +0,7 a partir do mês 12; Platt e retreino ajustados no mês 12, avaliados no mês 13",
            baseline="manter o modelo como está", sample=f"ajuste {len(fit_cohort)}, avaliação {len(eval_cohort)}",
            expected="AUC igual em manter/recalibrar; Brier e ECE melhores após recalibrar; retreino parecido",
            obtained={"platt": line, "options": rows, "auc_identical_keep_vs_recalibrate": same_rank},
            conclusion=("Recalibrar resolveu o nível sem mexer na ordem; retreinar não trouxe ganho material de ranking "
                        "e custa mais governança." if same_rank and better else "Resultado diferente do esperado."),
            limitations=["coortes do mesmo regime e mesmo tamanho; em produção a coorte de ajuste chega com 12 meses de atraso"],
            status="PASS" if same_rank and better else "FAIL",
            model_version=f"{syn.FAMILY}-1.0.0", dataset=self.synthetic_meta(eval_cohort, "base_rate_shift"))

    # ------------------------------------------------------------------ E04
    def e04_serving_skew(self):
        c = self.champion
        contract, contract_hash = srv.contract_from_pin(c.consumer, c.schema)
        good = dict(c.golden[0]["input"])
        cases = {"missing_field": {k: v for k, v in good.items() if k != "PAY_0"},
                 "excluded_attribute": {**good, "SEX": 2},
                 "string_dtype": {**good, "LIMIT_BAL": "230000"},
                 "nan_value": {**good, "BILL_AMT1": float("nan")},
                 "out_of_range": {**good, "PAY_0": 12},
                 "non_integer_status": {**good, "PAY_2": 1.5}}
        refused = {}
        for name, rec in cases.items():
            errs = contract.validate_record(rec)
            leaked = any(str(rec.get(e.get("field"))) in json.dumps(e) for e in errs if e.get("field") in rec
                         and str(rec.get(e.get("field"))) not in ("", "None"))
            refused[name] = {"refused": bool(errs), "codes": sorted({e["error"] for e in errs}), "echoes_value": leaked}
        reordered = dict(reversed(list(good.items())))
        order_parity = float(abs(c.predict_pd(pd.DataFrame([good]))[0] - c.predict_pd(pd.DataFrame([reordered]))[0]))
        # divergent preprocessing at serving: utilization in percent instead of ratio
        real_engineer = c.engineer
        def skewed(df):
            out = real_engineer(df)
            out["utilization"] = out["utilization"] * 100
            return out
        c.engineer = skewed
        try:
            skew = c.golden_parity()
        finally:
            c.engineer = real_engineer
        # synthetic validator
        syn_cases = {"missing": {"debt_ratio": 0.3, "delinquencies": 0, "utilization": 0.2, "income_k": 50.0},
                     "out_of_range": {"debt_ratio": 9.0, "delinquencies": 0, "utilization": 0.2, "income_k": 50.0, "tenure_years": 3.0}}
        syn_refused = {}
        for name, rec in syn_cases.items():
            try:
                syn.scoring_core.validate_records({"records": [rec]})
                syn_refused[name] = False
            except ValueError:
                syn_refused[name] = True
        ok = all(r["refused"] and not r["echoes_value"] for r in refused.values()) and order_parity == 0.0 \
            and not skew["passed"] and all(syn_refused.values())
        return self.record(
            "E04", "Contrato de features e serving skew",
            hypothesis="Entradas fora do contrato são recusadas antes do score e um pré-processamento divergente é pego pela paridade golden.",
            intervention="campo ausente, atributo excluído, dtype texto, NaN, fora de faixa, status não inteiro, ordem trocada e utilization em %",
            baseline="golden_samples.json (25) e FeatureContract do Credit Score no pin",
            sample="casos unitários + 25 goldens", expected="todas recusadas sem ecoar valor; paridade falha só no skew",
            obtained={"contract_sha256": contract_hash, "refusals": refused, "column_order_pd_delta": order_parity,
                      "skewed_preprocessing_parity": skew, "synthetic_validator_refusals": syn_refused},
            conclusion=("O contrato falha fechado e a paridade golden detecta o skew de pré-processamento; o reparo é no "
                        "pipeline, não um retreino." if ok else "Alguma entrada inválida passou: corrigir antes de seguir."),
            limitations=["goldens provam paridade de implementação, não desempenho generalizável"],
            status="PASS" if ok else "FAIL", model_version=f"riskcredit {c.model_version}",
            dataset={"golden_samples": len(c.golden)})

    # ------------------------------------------------------------------ E05
    def e05_label_delay(self):
        months = range(24, 30)
        cur = syn.history(months, ROWS, SEED + 6)
        early = mon.window(self.reference, cur, as_of=30, policy=self.policy)
        late_a = mon.window(self.reference, cur, as_of=42, policy=self.policy)
        late_b = mon.window(self.reference, cur, as_of=42, policy=self.policy)
        status = syn.labels_as_of(cur, 30)
        # the wrong way: every label not yet observed counted as good (0)
        naive_y = ((status == "DEFAULTED_EARLY") | ((status == "MATURED") & (cur[syn.TARGET] == 1))).astype(float).to_numpy()
        naive_bad_rate = float(naive_y.mean())
        true_bad_rate = float(cur[syn.TARGET].mean())
        p = syn.champion_pd(cur)
        outcomes = srv.outcome_events(cur.head(200), 30)
        contract_ok = all(not validate("credit_outcome_event.v1", e) for e in outcomes)
        idempotent = digest(late_a) == digest(late_b)
        ok = early["performance"]["status"] == "NOT_YET_MATURED" and late_a["performance"]["status"] in ("OK", "ALERT") \
            and idempotent and contract_ok and naive_bad_rate < true_bad_rate
        self.windows += [early, late_a]
        return self.record(
            "E05", "Atraso de labels e maturidade",
            hypothesis="Sem maturação, a performance não existe; tratar label ausente como 0 subestima o risco.",
            intervention="mesma safra (meses 24-29) avaliada em as_of 30 (janelas abertas) e as_of 42 (maduras)",
            baseline="labels completos do gerador", sample=f"{len(cur)} contratos",
            expected="NOT_YET_MATURED em 30; métricas em 42; recomputo idêntico; taxa ingênua < taxa real",
            obtained={"as_of_30": early["performance"], "as_of_42_status": late_a["performance"]["status"],
                      "as_of_42_auc": late_a["performance"].get("metrics", {}).get("auc"),
                      "psi_available_at_30": early["stability"]["score_psi"],
                      "naive_bad_rate_unknown_as_good": naive_bad_rate, "true_bad_rate": true_bad_rate,
                      "naive_auc_unknown_as_good": m.auc(naive_y, p) if 0 < naive_y.sum() < len(naive_y) else None,
                      "idempotent_recompute": idempotent, "outcome_events_valid": contract_ok},
            conclusion=("Antes da maturidade só PSI e qualidade são legítimos; o recomputo após a chegada dos labels é "
                        "idempotente." if ok else "Maturidade mal tratada: corrigir."),
            limitations=["defaults antecipados ficam visíveis, mas não formam taxa de maus antes do fechamento"],
            status="PASS" if ok else "FAIL", model_version=f"{syn.FAMILY}-1.0.0", dataset=self.synthetic_meta(cur))

    # ------------------------------------------------------------------ E06
    def e06_leakage(self):
        from sklearn.linear_model import LogisticRegression

        train = syn.history(REF_MONTHS, ROWS, SEED + 7)
        test = syn.history(range(6, 8), ROWS, SEED + 8)
        rng = np.random.default_rng(SEED)
        for frame in (train, test):
            # collections contact: recorded by the collections team AFTER a default, read off the matured file.
            # A proxy of the target itself (like using an old score band or the event as a feature).
            post = frame["event_month"] >= 0
            noise = rng.random(len(frame)) < 0.10
            frame["collections_contact"] = np.where(noise, 1 - post, post).astype(float)
            frame["collections_contact_available_month"] = frame["application_month"] + syn.HORIZON_MONTHS
        feats = syn.FEATURES
        def fit_auc(cols):
            model = LogisticRegression(max_iter=2000).fit(train[cols], train[syn.TARGET])
            return m.auc(test[syn.TARGET].to_numpy(float), model.predict_proba(test[cols])[:, 1])
        auc_clean, auc_leak = fit_auc(feats), fit_auc(feats + ["collections_contact"])
        availability = {"collections_contact": int((train["collections_contact_available_month"] > train["application_month"]).all())}
        blocked = [f for f, late in availability.items() if late]
        # temporal validation: drifting concept over time; random split is optimistic vs prospective OOT with embargo
        # the relation moves AWAY from what early data taught: utilization and debt lose (then invert) their effect
        drift = syn.history(range(0, 24), 800, SEED + 10,
                            lambda mo: syn.Regime(truth={**reg.TRUTH, "utilization": 2.3 - 0.15 * mo,
                                                         "debt_ratio": 2.2 - 0.06 * mo}))
        idx = rng.permutation(len(drift))
        rnd_train, rnd_test = drift.iloc[idx[: len(idx) * 7 // 10]], drift.iloc[idx[len(idx) * 7 // 10:]]
        oot_train = drift[drift.application_month <= 9]
        oot_test = drift[drift.application_month >= 9 + 12]  # 12-month embargo = performance window
        def auc_of(tr, te):
            model = LogisticRegression(max_iter=2000).fit(tr[feats], tr[syn.TARGET])
            return m.auc(te[syn.TARGET].to_numpy(float), model.predict_proba(te[feats])[:, 1])
        auc_random, auc_oot = auc_of(rnd_train, rnd_test), auc_of(oot_train, oot_test)
        overlap = len(set(rnd_train.customer) & set(rnd_test.customer)) / max(len(set(rnd_test.customer)), 1)
        ok = auc_leak > auc_clean + 0.05 and blocked == ["collections_contact"] and auc_random > auc_oot
        return self.record(
            "E06", "Leakage e validação temporal",
            hypothesis="Uma variável posterior ao desfecho infla a AUC; o gate de disponibilidade a barra; split aleatório é otimista sob drift.",
            intervention="feature 'collections_contact' disponível só 3 meses após a aplicação; conceito que muda mês a mês",
            baseline="mesmo modelo sem a feature vazada; OOT prospectivo com embargo de 12 meses",
            sample=f"treino {len(train)}, teste {len(test)}; temporal {len(drift)}",
            expected="AUC com vazamento muito maior; feature bloqueada; AUC aleatória > AUC OOT",
            obtained={"auc_clean": auc_clean, "auc_with_leak": auc_leak, "blocked_by_availability_gate": blocked,
                      "auc_random_split": auc_random, "auc_prospective_oot_embargo12": auc_oot,
                      "random_split_customer_overlap": overlap},
            conclusion=("Modelo 'bom demais' era vazamento e foi barrado antes do treino; a avaliação certa respeita o "
                        "tempo e o embargo de maturação." if ok else "Leakage não detectado: corrigir."),
            limitations=["vazamento construído para ser óbvio; vazamentos reais são proxies sutis (ex.: faixa de score antigo como alvo)"],
            status="PASS" if ok else "FAIL", model_version="logistic (sklearn) offline",
            dataset=self.synthetic_meta(train, "leakage"))

    # ------------------------------------------------------------------ E07
    def e07_shap_stability(self):
        import yaml

        E = self.ensure_explainer()
        sample, ref_out = self.shap_reference
        stress = yaml.safe_load(self.champion.producer.read("configs/v3.yaml"))["stress"]["scenarios"]["combinado_severo"]
        shifted = sample.copy()
        bills = [f"BILL_AMT{i}" for i in range(1, 7)]
        pays = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]
        shifted[bills] = shifted[bills] * stress["bill_mult"]
        shifted[pays] = (shifted[pays] + stress["pay_shift"]).clip(upper=9)
        shifted["LIMIT_BAL"] = shifted["LIMIT_BAL"] * stress["limit_mult"]
        payamt = [f"PAY_AMT{i}" for i in range(1, 7)]
        shifted[payamt] = shifted[payamt] * stress["payamt_mult"]
        cur_out = E.explain(shifted)
        drift = ex.explanation_drift(ref_out["phi"], cur_out["phi"], self.champion.features)
        # stratify: compare only rows whose PD band is the same in both, to separate mix from model use
        band_ref = np.digitize(ref_out["pd"], [0.1, 0.2, 0.35])
        band_cur = np.digitize(cur_out["pd"], [0.1, 0.2, 0.35])
        mid = (band_ref == 1) & (band_cur == 1)
        strat = ex.explanation_drift(ref_out["phi"][mid], cur_out["phi"][mid], self.champion.features) if mid.sum() > 50 else None
        # negative test: background drawn from the shifted population (inconsistent reference)
        bad = ex.Explainer(self.champion, shifted.rename(columns={}), size=100, seed=SEED)
        base_shift = bad.base_value - E.base_value
        profiles = ex.fictitious_profiles(self.champion, self.test, rc.evaluate(self.champion, self.test)["pd"])
        prof_out = E.explain(profiles)
        reasons = {label: ex.local_reasons(prof_out["phi"][i], self.champion.features, prof_out["frame"].iloc[i].to_numpy(), E.base_value)
                   for i, label in enumerate(profiles.index)}
        plots = []
        if self.plots_dir is not None:
            plots = ex.plots(ref_out, self.champion.features, E.base_value,
                             {label: {"phi": prof_out["phi"][i], "values": prof_out["frame"].iloc[i].to_numpy()}
                              for i, label in enumerate(profiles.index)}, self.plots_dir, drift_phi=cur_out["phi"])
        perm = ex.permutation_importance_auc(self.champion, self.test.sample(3000, random_state=SEED),
                                             self.test.sample(3000, random_state=SEED)[rc.TARGET].to_numpy(float),
                                             self.champion.features, SEED, repeats=2)[:8]
        ok = cur_out["additivity_max_abs_error"] < 1e-4 and abs(base_shift) > 0.05 and drift["rank_spearman"] < 0.999
        return self.record(
            "E07", "Estabilidade das explicações (SHAP) sob deslocamento de população",
            hypothesis="Com o mesmo modelo, a mudança de população muda as atribuições; trocar o background quebra a comparação.",
            intervention=f"estresse 'combinado_severo' do RiskCredit ({stress}) aplicado à mesma amostra",
            baseline="SHAP da amostra de teste com background fixo do treino",
            sample=f"{len(sample)} linhas; estratificado faixa média {int(mid.sum())}",
            expected="ranking e magnitudes mudam; aditividade mantida; background incompatível desloca o base value",
            obtained={"explainer": E.config, "global_reference": ex.global_importance(ref_out["phi"], self.champion.features)[:10],
                      "drift": drift, "drift_same_pd_band": strat, "background_mismatch_base_shift_logodds": base_shift,
                      "additivity_shifted": cur_out["additivity_max_abs_error"], "fictitious_profiles": profiles.to_dict("index"),
                      "reason_codes": reasons, "permutation_importance_auc_drop": perm, "plots": plots,
                      "mean_pd_reference": float(ref_out["pd"].mean()), "mean_pd_shifted": float(cur_out["pd"].mean())},
            conclusion=("As atribuições mudaram com a população e com o background; comparar explicações exige mesmo "
                        "modelo, escala e background, e a mudança descreve uso do modelo, não causa." if ok else
                        "Resultado diferente do esperado."),
            limitations=["SHAP interventional redistribui crédito entre features correlacionadas (PAY_0, max_delay, mean_delay)",
                         "perfis fictícios são medianas por faixa, não pessoas"],
            status="PASS" if ok else "FAIL", model_version=f"riskcredit {self.champion.model_version}",
            dataset=self.uci_dataset(len(sample)))

    # ------------------------------------------------------------------ E08
    def _fairness(self, cur):
        fair = self.policy["fairness"]
        y, p = cur[syn.TARGET].to_numpy(float), syn.champion_pd(cur)
        approve = p < CUTOFF
        groups = {}
        rng = np.random.default_rng(SEED)
        for g in ("A", "B"):
            mask = (cur["group"] == g).to_numpy()
            groups[g] = {"n": int(mask.sum()), "approval_rate": float(approve[mask].mean()),
                         "tpr_bad_refused": float((~approve[mask] & (y[mask] == 1)).sum() / max((y[mask] == 1).sum(), 1)),
                         "fpr_good_refused": float((~approve[mask] & (y[mask] == 0)).sum() / max((y[mask] == 0).sum(), 1)),
                         "mean_pd": float(p[mask].mean()), "bad_rate": float(y[mask].mean()),
                         "calibration_gap_pp": float((p[mask].mean() - y[mask].mean()) * 100)}
        a, b = (cur["group"] == "A").to_numpy(), (cur["group"] == "B").to_numpy()
        boots = []
        for _ in range(500):
            ia, ib = rng.choice(np.where(a)[0], a.sum()), rng.choice(np.where(b)[0], b.sum())
            boots.append(approve[ib].mean() / approve[ia].mean())
        air = groups["B"]["approval_rate"] / groups["A"]["approval_rate"]
        from sklearn.linear_model import LogisticRegression
        proxy = LogisticRegression(max_iter=2000).fit(cur[syn.FEATURES], (cur["group"] == "B").astype(int))
        proxy_auc = m.auc((cur["group"] == "B").astype(float).to_numpy(), proxy.predict_proba(cur[syn.FEATURES])[:, 1])
        decision = "HUMAN_REVIEW_REQUIRED" if air < fair["air_threshold"] and min(g["n"] for g in groups.values()) >= fair["min_group_n"] else "NO_FLAG"
        return {"groups": groups, "air_b_vs_a": air,
                "air_ci95": [float(np.quantile(boots, 0.025)), float(np.quantile(boots, 0.975))],
                "proxy_auc_group_from_features": proxy_auc, "decision": decision}

    def e08_fairness(self):
        moderate = syn.history(range(8, 11), ROWS, SEED + 11)
        strong = syn.history(range(8, 11), ROWS, SEED + 11, lambda mo: syn.Regime(group_b_income=0.45))
        res_moderate, res_strong = self._fairness(moderate), self._fairness(strong)
        cur = moderate
        # RiskCredit (public): reproduce AIR age <=25 vs 26-35 at the champion's profit cutoff 0.12
        pd_rc = rc.evaluate(self.champion, self.test)["pd"]
        age = self.test["AGE"].to_numpy()
        appr = pd_rc < self.champion.card["threshold_max_expected_profit"]
        young, ref = age <= 25, (age >= 26) & (age <= 35)
        rc_air = float(appr[young].mean() / appr[ref].mean())
        return self.record(
            "E08", "Fairness e política",
            hypothesis="Sem usar o atributo, um proxy (renda) pode gerar impacto adverso; o gate pede revisão humana.",
            intervention=f"grupo sintético B ganha 20% menos; cutoff fixo {CUTOFF} para todos (nenhum cutoff por grupo)",
            baseline="grupo A", sample=f"{len(cur)} contratos maduros",
            expected="proxy moderado pode não acionar; proxy forte deve dar AIR < 0,8 e HUMAN_REVIEW_REQUIRED",
            obtained={"moderate_proxy_income_x0_8": res_moderate, "strong_proxy_income_x0_45": res_strong,
                      "riskcredit_air_age_le25_vs_26_35": rc_air, "riskcredit_air_reported": 0.563},
            conclusion=(f"Proxy moderado: {res_moderate['decision']}; proxy forte: {res_strong['decision']}. Corrigir viés "
                        "não é ajustar cutoff por grupo; é revisar variáveis-proxy, política e dados."),
            limitations=["grupo sintético; a regra 0,8 é triagem, não teste jurídico", "AIR depende do cutoff escolhido"],
            status=("PASS_WITH_FINDINGS" if res_strong["decision"] == "HUMAN_REVIEW_REQUIRED" else "FAIL"),
            model_version=f"{syn.FAMILY}-1.0.0 + riskcredit {self.champion.model_version}", dataset=self.synthetic_meta(cur))

    # ------------------------------------------------------------------ E09
    def e09_financial(self):
        cur = syn.history(range(8, 11), ROWS, SEED + 12)
        y, p = cur[syn.TARGET].to_numpy(float), syn.champion_pd(cur)
        ead = 10_000 * (1 + cur["utilization"].to_numpy())
        lgd, margin = 0.60, 0.12
        curve = fin.cutoff_curve(y, p, ead, lgd, margin, [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.60, 1.01])
        best = max(curve, key=lambda r: r["result_before_costs"])
        worked = {"pd": 0.08, "lgd": 0.60, "ead": 10_000, "el": float(fin.expected_loss(0.08, 0.60, 10_000)),
                  "margin_12pct": 1200.0, "result_before_costs": 1200.0 - float(fin.expected_loss(0.08, 0.60, 10_000))}
        p_up = syn.champion_pd(cur, {**syn.scoring_core.COEFFICIENTS, "intercept": syn.scoring_core.COEFFICIENTS["intercept"] + 0.5})
        decomposition = {"pd_up_only": fin.decompose_el_change(p, ead, p_up, ead, lgd),
                         "ead_up_20pct_only": fin.decompose_el_change(p, ead, p, ead * 1.2, lgd)}
        sample = np.random.default_rng(SEED).choice(len(p), 2000, replace=False)
        tails = [fin.portfolio_loss_distribution(p[sample], lgd, ead[sample], rho, 8000, SEED) for rho in (0.0, 0.12)]
        # RiskCredit monthly EL, in its own horizon (next month) and currency; never x12
        pd_rc = rc.evaluate(self.champion, self.test)["pd"]
        ead_rc = fin.ead_revolving(self.test["LIMIT_BAL"], self.test["BILL_AMT1"], 0.60)
        el_rc_month = float(fin.expected_loss(pd_rc, 0.75, ead_rc).sum())
        ifrs = fin.ifrs17_panel(rc.Pinned("ifrs17"))
        findings = ["RiskCredit configs/v3.yaml declara economia de 12 meses sobre uma PD de mês seguinte: usar só no horizonte mensal"]
        ok = abs(worked["el"] - 480) < 1e-9 and abs(tails[0]["expected_loss_analytic"] - tails[1]["expected_loss_analytic"]) < 1e-6 \
            and tails[1]["var_0.999"] > tails[0]["var_0.999"]
        return self.record(
            "E09", "Impacto financeiro no mesmo horizonte",
            hypothesis="EL só soma no mesmo horizonte; correlação não muda a EL mas engorda a cauda; PD e EAD mexem a perda por canais diferentes.",
            intervention="curva de cutoff, PD +0,5 log-odds vs EAD +20%, cópula de um fator com rho 0 e 0,12",
            baseline="carteira sintética madura, LGD 60%, margem 12% (ilustrativas)", sample=f"{len(cur)} contratos; cauda {len(sample)}",
            expected="exemplo 8% x 60% x 10.000 = 480; EL igual com e sem correlação; VaR 99,9% maior com rho",
            obtained={"worked_example": worked, "cutoff_curve": curve, "best_cutoff_illustrative": best,
                      "el_decomposition": decomposition, "tail": tails,
                      "riskcredit_el_next_month_ntd": el_rc_month, "riskcredit_horizon": "next month (do not annualise by x12)",
                      "hazard_bridge_example": {"monthly_pd": 0.02, "constant_hazard_12m": m.hazard_to_horizon(0.02, 12), "wrong_x12": 0.24},
                      "ifrs17_ecl_panel": {k: ifrs[k] for k in ("source", "population", "horizon", "not_comparable_with")},
                      "ifrs17_summary_keys": sorted(ifrs["summary"])[:20], "ifrs17_lifetime_pd": ifrs["lifetime_pd_benchmark"],
                      "findings": findings},
            conclusion="Política e modelo afetam a perda por caminhos distintos; o cutoff ótimo depende de margem, custo e capital, não de 0,5.",
            limitations=["premissas monetárias ilustrativas", "ECL lifetime do IFRS17_Risk é outra população sintética e não foi somada"],
            status="PASS_WITH_FINDINGS" if ok else "FAIL", model_version=f"{syn.FAMILY}-1.0.0 + riskcredit {self.champion.model_version}",
            dataset=self.synthetic_meta(cur))

    # ------------------------------------------------------------------ E10 / E11
    def e10_challenger(self):
        from sklearn.ensemble import HistGradientBoostingClassifier

        g = self.governed
        train_rows = list(zip(syn.records(self.reference), self.reference[syn.TARGET].tolist()))
        coef_v11 = reg.fit(train_rows)
        evalset = syn.history(range(8, 12), ROWS, SEED + 13)
        y = evalset[syn.TARGET].to_numpy(float)
        p_champ, p_v11 = syn.champion_pd(evalset), syn.champion_pd(evalset, coef_v11)
        tree = HistGradientBoostingClassifier(max_depth=3, max_iter=200, learning_rate=0.05, random_state=SEED)
        tree.fit(self.reference[syn.FEATURES], self.reference[syn.TARGET])
        p_tree = tree.predict_proba(evalset[syn.FEATURES])[:, 1]
        def latency(fn):
            t = time.perf_counter()
            for _ in range(5):
                fn()
            return (time.perf_counter() - t) / 5 / len(evalset) * 1e6
        table = {}
        for name, p in (("champion_1.0.0", p_champ), ("logistic_refit_1.1.0", p_v11), ("tree_offline", p_tree)):
            table[name] = {**m.discrimination(y, p), **m.calibration(y, p)}
        table["champion_1.0.0"]["us_per_row"] = latency(lambda: syn.champion_pd(evalset))
        table["logistic_refit_1.1.0"]["us_per_row"] = latency(lambda: syn.champion_pd(evalset, coef_v11))
        table["tree_offline"]["us_per_row"] = latency(lambda: tree.predict_proba(evalset[syn.FEATURES]))
        paired = {"v11_vs_champion_auc": m.paired_bootstrap(y, p_champ, p_v11, m.auc, 300, SEED),
                  "tree_vs_v11_auc": m.paired_bootstrap(y, p_v11, p_tree, m.auc, 300, SEED),
                  "v11_vs_champion_brier": m.paired_bootstrap(y, p_champ, p_v11, m.brier, 300, SEED)}
        v11 = g.register("1.1.0", coef_v11, {"source": "refit on months 0-5", "rows": len(train_rows)})
        shadow = reg.shadow(g.registry.load("1.0.0")[0]["coefficients"], coef_v11, syn.records(evalset.head(1000)))
        served_before = g.registry.champion()
        decision = g.registry.gate(v11, self.holdout)
        steps = {}
        try:
            g.promote(decision, LAB_TODAY)
            steps["promote_without_approval"] = "accepted"
        except reg.Rejected as exc:
            steps["promote_without_approval"] = exc.reason
        try:
            g.approve(v11, gov.LAB_OWNER, LAB_TODAY, "owner approving own model must be refused by policy")
            steps["owner_self_approval"] = "accepted"
        except reg.Rejected as exc:
            steps["owner_self_approval"] = exc.reason
        g.approve(v11, gov.LAB_APPROVER, LAB_TODAY, "independent lab review: gate passed, shadow agreement checked")
        previous = g.promote(decision, LAB_TODAY) if decision["passed"] else None
        steps["authorised_promotion"] = {"passed_gate": decision["passed"], "reasons": decision["reasons"], "previous": previous,
                                         "champion_now": g.registry.champion()}
        # a worse candidate: drops utilization (as if a feature pipeline broke) -> gate must refuse
        worse = dict(coef_v11, utilization=0.0)
        v12 = g.register("1.2.0", worse, {"source": "candidate without utilization"})
        d12 = g.registry.gate(v12, self.holdout)
        g.approve(v12, gov.LAB_APPROVER, LAB_TODAY, "approval does not override a failed technical gate")
        try:
            g.promote(d12, LAB_TODAY)
            steps["worse_candidate"] = "accepted"
        except reg.Rejected as exc:
            steps["worse_candidate"] = {"refused": exc.reason, "gate_reasons": d12["reasons"], "champion_kept": g.registry.champion()}
        refusal = gov.riskcredit_refusal(self.champion, self.signer, self.workdir / "registry-riskcredit-probe")
        ok = (steps["promote_without_approval"] == "no_human_approval" and steps["owner_self_approval"] == "segregation_of_duties"
              and steps["authorised_promotion"]["champion_now"] == "1.1.0" and isinstance(steps["worse_candidate"], dict)
              and refusal["refused_reason"] == "out_of_scope_model"
              and refusal["approval_status_after"] == "PendingManualApproval")
        return self.record(
            "E10", "Challenger, shadow e promoção governada",
            hypothesis="Promover exige gate técnico E aprovação humana independente; um candidato pior é barrado; o RiskCredit pendente não entra.",
            intervention="refit logístico 1.1.0, árvore offline, candidato 1.2.0 sem utilization, tentativa de registrar o RiskCredit",
            baseline=f"champion {served_before} (scoring_core)", sample=f"avaliação {len(evalset)} maduros; holdout do gate {len(self.holdout)}",
            expected="sem aprovação: recusa; autoaprovação: recusa; 1.1.0 promovido; 1.2.0 recusado; RiskCredit out_of_scope_model",
            obtained={"comparison": table, "paired_bootstrap": paired, "shadow_band_agreement": shadow["band_agreement"],
                      "shadow_mean_abs_delta": shadow["mean_abs_delta"], "gate_1_1_0": decision["candidate"],
                      "steps": steps, "riskcredit_refusal": refusal},
            conclusion=("A promoção percorreu gate, shadow e aprovação independente; os bloqueios funcionaram e o "
                        "modelo público pendente continuou fora." if ok else "Algum controle falhou: bloquear."),
            limitations=["aprovador é uma identidade sintética de laboratório, não uma pessoa; árvore não é registrável no registry linear"],
            status="PASS" if ok else "FAIL", model_version=f"{syn.FAMILY} 1.0.0->1.1.0", dataset=self.synthetic_meta(evalset))

    def e11_rollback(self):
        g = self.governed
        champion_before = g.registry.champion()
        lab, outsider = self.signer, reg.Signer()
        coef = g.registry.load(champion_before)[0]["coefficients"]
        def attempt(pkg):
            try:
                g.registry.register(pkg)
                return "accepted"
            except reg.Rejected as exc:
                return exc.reason
        tampered = reg.package(lab, "1.3.0", coef)
        tampered["artifact"] = tampered["artifact"] + b" "  # one byte appended after signing
        bad_sig = reg.package(lab, "1.3.0", coef)
        bad_sig["signature"] = "00" * 64
        reordered = reg.package(lab, "1.3.0", coef, features=tuple(reversed(reg.FEATURES)))
        attempts = {"artifact_hash_mismatch": attempt(tampered), "invalid_signature": attempt(bad_sig),
                    "untrusted_signer": attempt(reg.package(outsider, "1.3.0", coef)),
                    "incompatible_features": attempt(reordered),
                    "version_not_newer": attempt(reg.package(lab, "1.0.5", coef)),
                    "parity_regression": attempt(reg.package(lab, "1.3.0", coef, golden_from=dict(coef, intercept=coef["intercept"] + 1))),
                    "out_of_scope_model": attempt(reg.package(lab, "1.3.0", coef, model="riskcredit-pd-12m"))}
        preserved = g.registry.champion() == champion_before
        # overdue review blocks promotion of a newly approved candidate but not an authorised rollback
        v13 = g.register("1.3.0", dict(coef), {"source": "re-signed copy of the champion"})
        g.approve(v13, gov.LAB_APPROVER, LAB_TODAY, "approved now; review falls due before the attempted promotion")
        later = LAB_TODAY + timedelta(days=self.policy["governance"]["review_interval_days"] + 20)
        try:
            g.promote(g.registry.gate(v13, self.holdout), later)
            overdue = "accepted"
        except reg.Rejected as exc:
            overdue = exc.reason
        golden_before = g.registry.serve(reg.GOLDEN)
        target = g.rollback("E11: simulated incident on the promoted version", later)
        version_after, served = g.registry.serve(reg.GOLDEN)
        expected = [reg.predict(g.registry.load(target)[0]["coefficients"], row) for row in reg.GOLDEN]
        audit = g.registry.verify_chain()
        events = [e["event"] for e in g.registry._entries()]
        ok = all(attempts[k] == k for k in attempts) and preserved and overdue == "review_overdue" and target == "1.0.0" \
            and served == expected
        return self.record(
            "E11", "Rollback e segurança do registry",
            hypothesis="Pacotes adulterados, de outro signer, fora de escopo ou não mais novos são recusados sem tocar o champion; rollback explícito volta a uma versão autorizada.",
            intervention="hash, assinatura, signer, ordem de features, versão, paridade golden, modelo fora de escopo; revisão vencida; rollback",
            baseline=f"champion {champion_before}", sample="pacotes unitários + 3 goldens",
            expected="cada recusa com o motivo certo; champion preservado; promoção com revisão vencida recusada; rollback para 1.0.0",
            obtained={"refusals": attempts, "champion_preserved": preserved, "promotion_with_overdue_review": overdue,
                      "rollback_target": target, "served_version_after": version_after, "golden_before": golden_before,
                      "golden_after_equals_reference": served == expected, "audit_entries_verified": audit,
                      "audit_events": {e: events.count(e) for e in sorted(set(events))}},
            conclusion=("O registry falhou fechado em todos os ataques e o rollback restaurou previsões de referência com "
                        "trilha encadeada verificada." if ok else "Controle falhou: bloquear."),
            limitations=["chave de assinatura efêmera de laboratório; não é PKI bancária"],
            status="PASS" if ok else "FAIL", model_version=f"{syn.FAMILY}", dataset={"golden": len(reg.GOLDEN)})

    # ------------------------------------------------------------------ E12 / E13
    def e12_operations(self):
        c = self.champion
        one = self.test.head(1)
        batch = self.test.head(50)
        def timings(fn, n):
            out = []
            for _ in range(n):
                t = time.perf_counter_ns()
                fn()
                out.append((time.perf_counter_ns() - t) / 1e6)
            return {"p50_ms": float(np.percentile(out, 50)), "p95_ms": float(np.percentile(out, 95)),
                    "p99_ms": float(np.percentile(out, 99)), "calls": n}
        single, batched = timings(lambda: c.predict_pd(one), 300), timings(lambda: c.predict_pd(batch), 100)
        E = self.ensure_explainer()
        t = time.perf_counter()
        E.explain(self.test.head(200))
        shap_ms_row = (time.perf_counter() - t) / 200 * 1000
        rec = syn.records(self.reference.head(32))
        lab = timings(lambda: syn.scoring_core.validate_records({"records": rec}), 300)
        return self.record(
            "E12", "Operação: latência do serving e custo do SHAP (in-process)",
            hypothesis="Score tabular é barato; SHAP por requisição é caro e deve ir para lote.",
            intervention="medição in-process; falha de réplica/HAProxy NÃO foi reexecutada aqui",
            baseline="prova pr22 (HAProxy, 3 réplicas) como referência histórica separada",
            sample="300 chamadas unitárias, 100 lotes de 50, SHAP 200 linhas",
            expected="ms por score; dezenas de ms por linha explicada",
            obtained={"riskcredit_single": single, "riskcredit_batch50": batched, "shap_ms_per_row": shap_ms_row,
                      "lab_validator_batch32": lab, "infra_failover": "not re-run; see index pr22 (historical)"},
            conclusion="Explicação em lote/amostra; incidente de infraestrutura e degradação estatística são monitorados por sinais diferentes.",
            limitations=["medido nesta máquina, sem rede nem container; não é SLO de produção"],
            status="PARTIAL", model_version=f"riskcredit {c.model_version}", dataset={"rows": 200})

    def e13_reproducibility(self, rerun_fn):
        missing = [name for name in REQUIRED_MODULES if importlib.util.find_spec(name) is None]
        absent_probe = importlib.util.find_spec("definitely_absent_credit_lab_dependency") is None
        first, second = rerun_fn(), rerun_fn()
        same = digest(first) == digest(second)
        ok = not missing and absent_probe and same
        return self.record(
            "E13", "Reprodutibilidade e dependências",
            hypothesis="Mesmos pins, seeds e dados geram o mesmo resultado; dependência ausente vira BLOCKED claro.",
            intervention="recomputo de E05 duas vezes; sondagem de módulo inexistente",
            baseline="primeira execução", sample="E05 completo",
            expected="hashes idênticos; módulos obrigatórios presentes; ausente detectado",
            obtained={"required_modules_missing": missing, "absent_dependency_reported_as": "BLOCKED" if absent_probe else "?",
                      "rerun_hash_identical": same, "rerun_sha256": digest(first),
                      "pins": {"riskcredit": self.champion.producer.pin, "creditscore": self.champion.consumer.pin}},
            conclusion="Resultado reprodutível a partir dos pins e seeds." if ok else "Não reprodutível: investigar.",
            limitations=["mesma máquina e mesmas versões de bibliotecas; outra versão do pandas muda o hash do frame"],
            status="PASS" if ok else ("BLOCKED" if missing else "FAIL"), model_version="n/a", dataset={})


def model_manifests(lab) -> list[dict]:
    """credit_model_manifest.v1 for the public champion (as found: pending, HIGH) and every lab-scorecard version."""
    c = lab.champion
    approval = c.producer.json("governance/approval_record.json")
    out = [{"model_id": f"{c.card['model_name']}:{c.model_version}", "family": c.card["model_name"],
            "version": c.model_version, "target_definition": c.card["target"], "horizon_months": 1,
            "intended_use": c.card["intended_use"], "dataset_origin": lab.uci_meta["source"],
            "dataset_hash": lab.uci_meta["cleaned_frame_hash"], "feature_schema_hash": c.hashes["feature_schema"],
            "artifact_hash": c.card["artifact_sha256"], "approval_status": c.approval_status,
            "risk_tier": approval["risk_tier"], "owner": "RiskCredit (public portfolio repository)",
            "review_due": None, "evidence": ["credit_risk E00", "credit_risk E10 (out_of_scope_model)"]}]
    state = lab.governed._state()
    registered = {e["version"]: e["detail"] for e in lab.governed.registry._entries() if e["event"] == "registered"}
    for version, record in sorted(state.items()):
        out.append({"model_id": f"{syn.FAMILY}:{version}", "family": syn.FAMILY, "version": version,
                    "target_definition": syn.TARGET_DEFINITION, "horizon_months": syn.HORIZON_MONTHS,
                    "intended_use": "synthetic lab demonstration of the governed lifecycle; no credit decision",
                    "dataset_origin": "synthetic (cloud360.credit_risk.synthetic)", "dataset_hash": digest({"generator": "cloud360.credit_risk.synthetic", "seed": SEED, "rows_per_month": ROWS}),
                    "feature_schema_hash": digest(syn.FEATURES), "artifact_hash": registered.get(version, {}).get("artifact_sha256", ""),
                    "signer_id": registered.get(version, {}).get("key_id"),
                    "approval_status": "LabApproved" if record.get("approved_by") else "PendingManualApproval",
                    "risk_tier": "LIMITED", "owner": record["owner"], "review_due": record.get("review_due"),
                    "evidence": ["credit_risk E10", "credit_risk E11"]})
    return jsonable(out)


def run(workdir, plots_dir=None, shap_rows: int = 1500) -> dict:
    lab = Lab(workdir, plots_dir, shap_rows)
    lab.setup_registry()
    order = [lab.e00_baseline, lab.e01_covariate, lab.e02_concept, lab.e03_calibration, lab.e04_serving_skew,
             lab.e05_label_delay, lab.e06_leakage, lab.e07_shap_stability, lab.e08_fairness, lab.e09_financial,
             lab.e10_challenger, lab.e11_rollback, lab.e12_operations]
    for step in order:
        try:
            step()
        except Exception as error:  # keep going; the failure is a result
            lab.record(step.__name__.split("_")[0].upper(), step.__name__, hypothesis="-", intervention="-", baseline="-",
                       sample="-", expected="-", obtained={"error": f"{type(error).__name__}: {str(error)[:400]}"},
                       conclusion="erro de execução", limitations=[], status="FAIL", model_version="-", dataset={})
    def rerun():
        cur = syn.history(range(24, 30), ROWS, SEED + 6)
        return mon.window(lab.reference, cur, as_of=42, policy=lab.policy)
    try:
        lab.e13_reproducibility(rerun)
    except Exception as error:
        lab.record("E13", "e13_reproducibility", hypothesis="-", intervention="-", baseline="-", sample="-", expected="-",
                   obtained={"error": f"{type(error).__name__}: {str(error)[:400]}"}, conclusion="erro de execução",
                   limitations=[], status="FAIL", model_version="-", dataset={})
    windows_valid = all(not validate("credit_monitoring_window.v1", jsonable(w)) for w in lab.windows)
    manifests = model_manifests(lab)
    manifest_errors = {m["model_id"]: validate("credit_model_manifest.v1", m) for m in manifests}
    return {"results": lab.results, "windows": jsonable(lab.windows), "windows_valid": windows_valid,
            "manifests": manifests, "manifest_errors": {k: v for k, v in manifest_errors.items() if v},
            "audit": [e for e in lab.governed.registry._entries()], "explainer": lab.explainer.config if lab.explainer else None,
            "uci": lab.uci_meta, "split": lab.split, "champion": {"model_version": lab.champion.model_version,
                                                                   "approval_status": lab.champion.approval_status,
                                                                   "hashes": lab.champion.hashes}}
