"""Build (and optionally execute) the ten study notebooks of the Credit Risk Lifecycle Lab.

  py -3.10 -B -m cloud360.credit_risk.notebooks              # write notebooks/credit_risk/*.ipynb (no outputs)
  py -3.10 -B -m cloud360.credit_risk.notebooks --execute    # also execute them locally (nbclient, ~2 min)
  py -3.10 -B -m cloud360.credit_risk.notebooks --execute --only 04

The notebooks are generated from this file, so the CLI and the notebooks never drift apart. Every notebook states
what its outputs are: SIMULADO (synthetic, fixed seed), RUN REAL LOCAL (public UCI data read at the RiskCredit pin)
or HISTÓRICO (read from indexed evidence). No private data, no secrets, no network. Executed outputs are scanned
for private names and local paths before being written.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "notebooks" / "credit_risk"
GUIDE = "../../docs/labs/credit_risk/INTERVIEW_STUDY_GUIDE.md"

SETUP = """import sys, pathlib, warnings
warnings.filterwarnings("ignore")
ROOT = pathlib.Path.cwd()
while not (ROOT / "cloud360").is_dir():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from cloud360.credit_risk import metrics as m, synthetic as syn
pd.set_option("display.width", 120); pd.set_option("display.max_columns", 12)
np.set_printoptions(precision=4, suppress=True)"""

PINNED = """from cloud360.credit_risk import riskcredit as rc
try:
    champion = rc.Champion()
    raw, uci_meta = rc.dataset(champion.producer, champion.card)
    train, test, split = rc.v3_split(raw, champion.producer)
    PINS = True
    print("RUN REAL LOCAL · RiskCredit", champion.model_version, "·", champion.approval_status, "· teste:", len(test), "contas")
except rc.SourceError as error:
    PINS = False
    print("BLOCKED · pins do RiskCredit/Credit Score indisponíveis nesta máquina:", type(error).__name__)"""


def header(number: str, title: str, kind: str, goals: list[str], guide: str) -> str:
    bullets = "\n".join(f"- {goal}" for goal in goals)
    return (f"# {number} · {title}\n\n**Tipo de saída:** {kind}\n\n**Objetivos**\n{bullets}\n\n"
            f"Leitura complementar: guia de estudo local, {guide} (fora do repositório público). Gerado por `cloud360/credit_risk/notebooks.py`.")


NOTEBOOKS = {
    "01_problem_data_target": [
        ("md", header("01", "Problema, dados e alvo", "SIMULADO (sintético, seed 7) e RUN REAL LOCAL (UCI no pin)",
                      ["definir evento, horizonte, unidade e data de observação",
                       "ver por que um label imaturo não pode virar 0",
                       "converter PD entre horizontes sem multiplicar por 12"], "§4.1 e §4.9")),
        ("code", SETUP),
        ("code", 'cohort = syn.cohort(month=0, rows=2000, seed=7)\n'
                 'print("Alvo:", syn.TARGET, "·", syn.TARGET_DEFINITION)\n'
                 'print("Horizonte:", syn.HORIZON_MONTHS, "meses · maturidade = mês da proposta + 12")\n'
                 'cohort[["application_month", "maturity_month", "event_month", syn.TARGET]].head()'),
        ("md", "Em que mês cada contrato tem label definitivo? Antes da maturidade só existem `DEFAULTED_EARLY` "
               "(o default já aconteceu) ou `UNKNOWN`."),
        ("code", 'for as_of in (6, 11, 12):\n'
                 '    status = syn.labels_as_of(cohort, as_of)\n'
                 '    print(f"visto no mês {as_of:>2}:", status.value_counts().to_dict())'),
        ("code", 'status = syn.labels_as_of(cohort, 6)\n'
                 'naive = (status == "DEFAULTED_EARLY").mean()   # tratar UNKNOWN como bom\n'
                 'print(f"taxa de maus ingênua no mês 6: {naive:.3f} · taxa real (12 meses): {cohort[syn.TARGET].mean():.3f}")'),
        ("md", "A taxa ingênua subestima o risco porque conta como bons os contratos cuja janela ainda está aberta. "
               "No cenário E05 da prova: 7,0% contra 24,2%."),
        ("code", 'monthly = 0.01\n'
                 'print("PD 12m correta  :", round(m.hazard_to_horizon(monthly, 12), 4))\n'
                 'print("PD 12m (errado) :", monthly * 12)\n'
                 'print("PD mensal de 20% ao ano:", round(1 - (1 - 0.20) ** (1 / 12), 5))'),
        ("code", PINNED),
        ("code", 'if PINS:\n'
                 '    print("card:", champion.card["model_name"], "·", champion.card["target"])\n'
                 '    print("taxa de default no UCI:", round(raw[rc.TARGET].mean(), 4), "·", len(raw), "contas")\n'
                 '    print("achado: o nome diz 12m, o alvo é o mês seguinte → horizonte 1 no manifesto do laboratório")'),
        ("md", "**Pergunta de entrevista:** *target de turnover vs default?* Eventos, políticas e horizontes "
               "diferentes; não troque um pelo outro. **Aprofundamento:** e se o hazard não for constante? "
               "Curva de sobrevivência por safra."),
    ],
    "02_woe_iv_scorecard": [
        ("md", header("02", "WoE, IV e scorecard", "SIMULADO (sintético, seeds 11 e 12)",
                      ["calcular WoE/IV com bins congelados no treino",
                       "comparar logística em WoE e em variáveis padronizadas no mesmo teste",
                       "escalar o scorecard (600 pontos em 50:1, PDO 20)"], "§4.2 e §4.3")),
        ("code", SETUP),
        ("code", 'train = syn.history(range(0, 6), 2000, 11)\n'
                 'test = syn.history(range(6, 8), 2000, 12)\n'
                 'y_tr, y_te = train[syn.TARGET].to_numpy(), test[syn.TARGET].to_numpy()\n'
                 'fitted = {f: m.woe_iv(train[f], y_tr) for f in syn.FEATURES}\n'
                 'pd.DataFrame({"IV": {f: round(v["iv"], 4) for f, v in fitted.items()}}).sort_values("IV", ascending=False)'),
        ("code", 'pd.DataFrame(fitted["utilization"]["table"])'),
        ("md", "WoE = ln(%bons/%maus): positivo = faixa mais segura. Os bins vêm **do treino** e são reaplicados ao teste "
               "(`woe_transform`); reajustar bins no teste é vazamento."),
        ("code", 'from sklearn.linear_model import LogisticRegression\n'
                 'from sklearn.preprocessing import StandardScaler\n'
                 'Xw_tr = np.column_stack([m.woe_transform(train[f], fitted[f]) for f in syn.FEATURES])\n'
                 'Xw_te = np.column_stack([m.woe_transform(test[f], fitted[f]) for f in syn.FEATURES])\n'
                 'woe_model = LogisticRegression(max_iter=1000).fit(Xw_tr, y_tr)\n'
                 'scaler = StandardScaler().fit(train[syn.FEATURES])\n'
                 'raw_model = LogisticRegression(max_iter=1000).fit(scaler.transform(train[syn.FEATURES]), y_tr)\n'
                 'p_woe = woe_model.predict_proba(Xw_te)[:, 1]\n'
                 'p_raw = raw_model.predict_proba(scaler.transform(test[syn.FEATURES]))[:, 1]\n'
                 'print("AUC WoE:", round(m.auc(y_te, p_woe), 4), "· AUC padronizada:", round(m.auc(y_te, p_raw), 4))\n'
                 'print("bootstrap pareado (padronizada − WoE):", m.paired_bootstrap(y_te, p_woe, p_raw, n=300))'),
        ("md", "Aqui a relação verdadeira é linear no log-odds, então o WoE (que discretiza) perde informação: "
               "a diferença pareada (padronizada − WoE) fica acima de zero. No RiskCredit público aconteceu o contrário (0,762 contra 0,753). **Meça os dois no "
               "mesmo split.**"),
        ("code", 'factor = 20 / np.log(2); offset = 600 - factor * np.log(50)\n'
                 'score = lambda p: offset + factor * np.log((1 - p) / p)\n'
                 'print(f"fator {factor:.2f} · offset {offset:.1f}")\n'
                 'for odds in (25, 50, 100):\n'
                 '    print(f"odds {odds:>3}:1 → score {score(1 / (odds + 1)):.0f} · PD {1 / (odds + 1):.4f}")\n'
                 'print("score médio no teste:", round(float(np.mean(score(p_woe))), 1))'),
        ("md", "**Pergunta:** *por que WoE piorou a logística?* Bins grossos perdem informação, monotonicidade forçada, "
               "poucos eventos por bin. A resposta honesta é medir."),
    ],
    "03_model_evaluation_and_calibration": [
        ("md", header("03", "Avaliação e calibração", "RUN REAL LOCAL (RiskCredit no pin) e SIMULADO (sintético)",
                      ["reproduzir AUC, Gini, KS, Brier e ECE do champion com IC",
                       "ver o efeito de empates no KS",
                       "recalibrar sem mudar a ordenação"], "§4.4 e §4.5")),
        ("code", SETUP),
        ("code", PINNED),
        ("code", 'if PINS:\n'
                 '    y = test[rc.TARGET].to_numpy(); p = champion.predict_pd(test)\n'
                 '    print("discriminação:", {k: round(v, 4) for k, v in m.discrimination(y, p).items() if isinstance(v, float)})\n'
                 '    print("calibração   :", {k: round(v, 4) for k, v in m.calibration(y, p).items() if isinstance(v, float)})\n'
                 '    print("AUC IC95     :", m.bootstrap_ci(y, p, m.auc, 300, 0))\n'
                 '    print("reportado    :", {k: champion.reported["test"][k] for k in rc.REPORTED_KEYS})'),
        ("md", "**Empates no KS.** Com scores arredondados há muitos empates; um KS calculado linha a linha muda conforme "
               "a ordem das linhas. A versão do pacote avalia a CDF nos valores únicos."),
        ("code", 'rng = np.random.default_rng(0)\n'
                 'yt = rng.binomial(1, 0.3, 4000); st = np.round(np.clip(0.3 + 0.2 * (yt - 0.3) + rng.normal(0, 0.2, 4000), 0, 1), 1)\n'
                 'def ks_row_order(y, s):\n'
                 '    o = np.argsort(s, kind="stable"); y = y[o]\n'
                 '    return float(np.max(np.abs(np.cumsum(y == 1) / (y == 1).sum() - np.cumsum(y == 0) / (y == 0).sum())))\n'
                 'perm = rng.permutation(4000)\n'
                 'print("KS linha a linha:", round(ks_row_order(yt, st), 4), "· após embaralhar:", round(ks_row_order(yt[perm], st[perm]), 4))\n'
                 'print("KS do pacote    :", round(m.ks(yt, st), 4), "· após embaralhar:", round(m.ks(yt[perm], st[perm]), 4))'),
        ("md", "**Calibração.** O lab-scorecard v1.0.0 superestima a PD (O/E ≈ 0,8). Ajusto Platt numa coorte e aplico "
               "em outra: o nível corrige, a AUC não muda (a transformação é monótona)."),
        ("code", 'from sklearn.linear_model import LogisticRegression\n'
                 'fit_c, eval_c = syn.history(range(0, 3), 2000, 31), syn.history(range(3, 6), 2000, 32)\n'
                 'logit = lambda p: np.log(p / (1 - p))\n'
                 'p_fit, p_eval = syn.champion_pd(fit_c), syn.champion_pd(eval_c)\n'
                 'platt = LogisticRegression(C=1e6).fit(logit(p_fit).reshape(-1, 1), fit_c[syn.TARGET])\n'
                 'p_rec = platt.predict_proba(logit(p_eval).reshape(-1, 1))[:, 1]\n'
                 'y_ev = eval_c[syn.TARGET].to_numpy()\n'
                 'for name, p in (("original", p_eval), ("recalibrada", p_rec)):\n'
                 '    c = m.calibration(y_ev, p)\n'
                 '    print(f"{name:<12} AUC {m.auc(y_ev, p):.4f} · O/E {c[\'o_e\']:.3f} · ECE {c[\'ece\']:.4f} · Brier {c[\'brier\']:.4f}")'),
        ("code", 'bins = pd.qcut(p_eval, 10, duplicates="drop")\n'
                 'rel = pd.DataFrame({"p": p_eval, "p_rec": p_rec, "y": y_ev}).groupby(bins, observed=True).mean()\n'
                 'fig, ax = plt.subplots(figsize=(4.5, 4))\n'
                 'ax.plot([0, 1], [0, 1], "--", color="grey", lw=1)\n'
                 'ax.plot(rel["p"], rel["y"], "o-", label="original"); ax.plot(rel["p_rec"], rel["y"], "s-", label="recalibrada")\n'
                 'ax.set_xlabel("PD prevista (média do decil)"); ax.set_ylabel("taxa observada"); ax.legend(); ax.set_title("Curva de confiabilidade")\n'
                 'plt.tight_layout(); plt.show()'),
        ("code", 'conf = m.confusion(y_ev, p_rec, 0.25)\n'
                 'print({k: round(v, 4) if isinstance(v, float) else v for k, v in conf.items()})\n'
                 'prev, tpr, fpr = 0.05, 0.80, 0.10\n'
                 'print("Bayes: P(mau|alerta) =", round(prev * tpr / (prev * tpr + (1 - prev) * fpr), 4))'),
        ("md", "**Pergunta:** *AUC alto e PD ruim?* Ordena bem, nível errado: recalibrar em coorte madura fora da amostra."),
    ],
    "04_shap_local_global": [
        ("md", header("04", "SHAP local e global", "RUN REAL LOCAL (RiskCredit no pin, 300 contas do teste)",
                      ["verificar a aditividade em log-odds",
                       "ver por que sigmoid(base) ≠ PD média",
                       "ler explicações locais e o efeito de features correlacionadas"], "§4.14")),
        ("code", SETUP),
        ("code", PINNED),
        ("code", 'if PINS:\n'
                 '    from cloud360.credit_risk import explain\n'
                 '    E = explain.Explainer(champion, train, size=100, seed=2026)\n'
                 '    sample = test.sample(n=300, random_state=0)\n'
                 '    out = E.explain(sample)\n'
                 '    print("erro máximo de aditividade:", out["additivity_max_abs_error"])\n'
                 '    print(f"base (log-odds) {E.base_value:.3f} → sigmoid {explain.sigmoid(E.base_value):.3f} · PD média {out[\'pd\'].mean():.3f}")'),
        ("md", "A base é a média da **margem** (log-odds) no background; a sigmoide é não linear, então a sigmoide da "
               "média não é a média das sigmoides (desigualdade de Jensen)."),
        ("code", 'if PINS:\n'
                 '    top = explain.global_importance(out["phi"], champion.features)[:8]\n'
                 '    display(pd.DataFrame(top))'),
        ("code", 'if PINS:\n'
                 '    i = int(np.argmax(out["pd"]))\n'
                 '    reasons = explain.local_reasons(out["phi"][i], champion.features, out["frame"].iloc[i].to_numpy(), E.base_value)\n'
                 '    print(f"PD da conta mais arriscada da amostra: {reasons[\'pd\']:.3f}")\n'
                 '    print("aumentam o risco:", reasons["raising_risk"])\n'
                 '    print("reduzem o risco :", reasons["lowering_risk"])'),
        ("code", 'if PINS:\n'
                 '    group = ["PAY_0", "max_delay", "mean_delay"]\n'
                 '    idx = [champion.features.index(f) for f in group if f in champion.features]\n'
                 '    corr = out["frame"][[champion.features[j] for j in idx]].corr().round(2)\n'
                 '    print("correlação entre as features de atraso:"); display(corr)\n'
                 '    print("|SHAP| médio do grupo somado:", round(float(np.abs(out["phi"][:, idx].sum(1)).mean()), 4))'),
        ("code", 'if PINS:\n'
                 '    order = np.argsort(np.abs(out["phi"]).mean(0))[::-1][:10]\n'
                 '    fig, ax = plt.subplots(figsize=(5, 3.6))\n'
                 '    ax.barh([champion.features[j] for j in order][::-1], np.abs(out["phi"][:, order]).mean(0)[::-1])\n'
                 '    ax.set_xlabel("|SHAP| médio (log-odds)"); ax.set_title("Importância global (300 contas)")\n'
                 '    plt.tight_layout(); plt.show()'),
        ("md", "**Pergunta:** *como explicar SHAP com features correlacionadas?* Explique o grupo, mostre a soma, "
               "teste a estabilidade com outro background. SHAP explica o modelo, não a causa."),
    ],
    "05_drift_and_label_maturity": [
        ("md", header("05", "Drift e maturidade de labels", "SIMULADO (sintético, seeds 21–24)",
                      ["PSI correto: bins da referência, missing e suavização",
                       "covariate drift (PSI alto, AUC estável) × concept drift (PSI baixo, AUC cai)",
                       "janela de monitoramento com NOT_YET_MATURED"], "§4.7–4.9")),
        ("code", SETUP + "\nfrom cloud360.credit_risk import monitoring as mon\npolicy = mon.load_policy()"),
        ("code", 'rng = np.random.default_rng(0)\n'
                 'a, b = rng.normal(0, 1, 5000), rng.normal(1, 1, 5000)\n'
                 'print("PSI N(0,1) × N(1,1):", round(m.psi(a, b)["psi"], 3))\n'
                 'def psi_wrong(r, c):  # erro comum: histograma recalculado em cada amostra\n'
                 '    hr = np.histogram(r, 10)[0] / len(r); hc = np.histogram(c, 10)[0] / len(c)\n'
                 '    return float(np.sum((hc - hr) * np.log((hc + 1e-6) / (hr + 1e-6))))\n'
                 'print("PSI com bins próprios por amostra (errado):", round(psi_wrong(a, b), 3))\n'
                 'c = b.copy(); c[:500] = np.nan\n'
                 'print("com 10% de missing no atual:", round(m.psi(a, c)["psi"], 3), "(o bucket de missing capta a mudança)")'),
        ("code", 'ref = syn.history(range(0, 3), 2000, 21)\n'
                 'cov = syn.history(range(3, 6), 2000, 22, lambda mo: syn.Regime(shift={"utilization": (1.0, 0.15), "debt_ratio": (1.3, 0.0)}))\n'
                 'truth = {**syn.registry.TRUTH, "utilization": 0.3, "debt_ratio": syn.registry.TRUTH["debt_ratio"] * 0.4}\n'
                 'con = syn.history(range(3, 6), 2000, 23, lambda mo: syn.Regime(truth=truth))\n'
                 'for name, cur in (("covariate", cov), ("concept", con)):\n'
                 '    w = mon.window(ref, cur, as_of=40, policy=policy)\n'
                 '    perf = w["performance"].get("metrics", {})\n'
                 '    print(f"{name:<9} PSI score {w[\'stability\'][\'score_psi\']:.3f} ({w[\'stability\'][\'level\']}) · "\n'
                 '          f"AUC {perf.get(\'auc\', float(\'nan\')):.3f} · ação: {w[\'action\']}")\n'
                 'base = mon.window(ref, syn.history(range(3, 6), 2000, 24), as_of=40, policy=policy)\n'
                 'print(f"sem mudança PSI score {base[\'stability\'][\'score_psi\']:.3f} · AUC {base[\'performance\'][\'metrics\'][\'auc\']:.3f}")'),
        ("md", "PSI responde se a **população** mudou; só labels maduros respondem se o **modelo** piorou."),
        ("code", 'recent = syn.history(range(20, 23), 2000, 25)\n'
                 'w = mon.window(ref, recent, as_of=26, policy=policy)\n'
                 'print("desempenho:", w["performance"]["status"], "·", w["performance"].get("note"))\n'
                 'print("estabilidade continua disponível:", w["stability"]["level"], round(w["stability"]["score_psi"], 4))'),
        ("code", 'feats = pd.Series({f: r["psi"] for f, r in mon.window(ref, cov, as_of=40, policy=policy)["stability"]["features"].items()})\n'
                 'fig, ax = plt.subplots(figsize=(5, 2.8)); feats.sort_values().plot.barh(ax=ax)\n'
                 'ax.axvline(0.10, ls="--", color="orange"); ax.axvline(0.25, ls="--", color="red"); ax.set_title("PSI por feature (covariate drift)")\n'
                 'plt.tight_layout(); plt.show()'),
        ("md", "**Pergunta:** *PSI alto sem labels?* Investigar população, dados e política; não retreinar."),
    ],
    "06_financial_impact_and_ecl": [
        ("md", header("06", "Impacto financeiro e ECL", "SIMULADO (sintético, seed 41) e referência IFRS17 no pin",
                      ["EL = PD × LGD × EAD no mesmo horizonte",
                       "cutoff pela economia, não 0,5",
                       "cauda da perda com correlação (Vasicek) e backtest de VaR"], "§4.6 e §4.11")),
        ("code", SETUP + "\nfrom cloud360.credit_risk import financial as fin"),
        ("code", 'print("EL do exemplo:", fin.expected_loss(np.array([0.08]), 0.60, np.array([10_000]))[0])\n'
                 'margin, loss = 0.12 * 10_000, 0.60 * 10_000\n'
                 'print("cutoff de equilíbrio p* = margem/(margem+perda):", round(margin / (margin + loss), 4))'),
        ("code", 'book = syn.history(range(0, 3), 2000, 41)\n'
                 'y, p = book[syn.TARGET].to_numpy(), syn.champion_pd(book)\n'
                 'ead = np.full(len(p), 10_000.0)\n'
                 'curve = pd.DataFrame(fin.cutoff_curve(y, p, ead, 0.60, 0.12, [0.10, 0.15, 0.20, 0.25, 0.30, 0.40]))\n'
                 'curve.round(3)'),
        ("code", 'fig, ax = plt.subplots(figsize=(5, 3)); ax.plot(curve["cutoff"], curve["result_before_costs"] / 1e6, "o-")\n'
                 'ax.set_xlabel("cutoff de PD"); ax.set_ylabel("resultado antes de custos (milhões)"); ax.set_title("Curva de cutoff")\n'
                 'plt.tight_layout(); plt.show()'),
        ("code", 'for rho in (0.0, 0.04, 0.15):\n'
                 '    d = fin.portfolio_loss_distribution(p[:3000], 0.60, ead[:3000], rho, sims=5000, seed=0)\n'
                 '    print(f"rho {rho:.2f}: EL {d[\'expected_loss_analytic\']/1e6:.2f} M · VaR 99,9% {d[\'var_0.999\']/1e6:.2f} M")'),
        ("code", 'print("Kupiec, 5 exceções em 250 dias a 99%:", {k: round(v, 4) for k, v in fin.kupiec_pof(5, 250, 0.99).items()})\n'
                 'print("decomposição da variação de EL:", {k: round(v, 1) for k, v in fin.decompose_el_change(p[:500], ead[:500], p[500:1000], ead[500:1000] * 1.2, 0.6).items()})'),
        ("code", 'from cloud360.credit_risk import riskcredit as rc\n'
                 'try:\n'
                 '    panel = fin.ifrs17_panel(rc.Pinned("ifrs17"))\n'
                 '    print("referência IFRS17_Risk (outra população sintética, não somar):", list(panel)[:8])\n'
                 'except rc.SourceError as error:\n'
                 '    print("BLOCKED · pin do IFRS17_Risk indisponível:", type(error).__name__)'),
        ("md", "**Pergunta:** *qual a diferença entre IFRS 9 e IFRS 17?* Instrumentos financeiros/ECL × contratos de seguro. "
               "**Por que PD mensal não é anual?** 1−(1−p)^12."),
    ],
    "07_registry_serving_parity": [
        ("md", header("07", "Registry, serving e paridade", "SIMULADO (registry em pasta temporária) e RUN REAL LOCAL (contrato no pin)",
                      ["registrar, aprovar com segregação e promover",
                       "servir pelo validador e emitir eventos por contrato",
                       "detectar skew com paridade golden"], "§4.15")),
        ("code", SETUP + "\nimport tempfile\nfrom datetime import date\nfrom cloud360 import mlops_registry as reg\n"
                         "from cloud360.credit_risk import governance as gov, serving\nfrom contracts.validate import validate"),
        ("code", 'tmp = tempfile.TemporaryDirectory()\n'
                 'g = gov.Governed(pathlib.Path(tmp.name) / "registry", reg.Signer(), review_days=180)\n'
                 'hold = syn.history(range(6, 8), 1000, 51)\n'
                 'holdout = list(zip(syn.records(hold), hold[syn.TARGET].tolist()))\n'
                 'v = g.register("1.0.0", dict(syn.scoring_core.COEFFICIENTS), {"source": "notebook"})\n'
                 'try:\n'
                 '    g.approve(v, gov.LAB_OWNER, date(2027, 1, 15), "self approval attempt by the owner")\n'
                 'except reg.Rejected as error:\n'
                 '    print("autoaprovação recusada:", error.reason)\n'
                 'g.approve(v, gov.LAB_APPROVER, date(2027, 1, 15), "independent review of holdout gate and calibration")\n'
                 'g.promote(g.registry.gate(v, holdout), date(2027, 1, 15))\n'
                 'print("champion:", g.registry.champion())'),
        ("code", 'events, pds = serving.serve_month(g, syn.cohort(30, 64, 52), 30, 0.25)\n'
                 'print(len(events), "eventos · erros de contrato:", sum(bool(validate("credit_prediction_event.v1", e)) for e in events))\n'
                 'print(serving.log_line(events[0]))'),
        ("md", "O log guarda o evento, não as features nem o cliente."),
        ("code", 'from cloud360.credit_risk import riskcredit as rc\n'
                 'try:\n'
                 '    champion = rc.Champion()\n'
                 '    print("paridade golden:", {k: champion.golden_parity()[k] for k in ("samples", "max_abs_delta", "passed")})\n'
                 '    print("hash produtor = consumidor:", champion.hashes["model_json"] == champion.hashes["served_model_json"])\n'
                 '    contract, contract_sha = serving.contract_from_pin(champion.consumer, champion.schema)\n'
                 '    print("contrato do Credit Score carregado do pin:", contract_sha[:12])\n'
                 'except rc.SourceError as error:\n'
                 '    print("BLOCKED:", type(error).__name__)'),
        ("md", "**Pergunta:** *diferença entre registry, MLflow, feature store e serving?* Ver tabela do guia §4.15."),
    ],
    "08_production_incident_case": [
        ("md", header("08", "Caso de produção: incidente ou drift?", "SIMULADO (sintético, seeds 61–62)",
                      ["distinguir quebra de dados de mudança de população",
                       "seguir a ordem: qualidade → estabilidade → desempenho maduro"], "§4.17 e §6")),
        ("code", SETUP + "\nfrom cloud360.credit_risk import monitoring as mon\npolicy = mon.load_policy()"),
        ("code", 'ref = syn.history(range(0, 3), 2000, 61)\n'
                 'broken = syn.history(range(3, 6), 2000, 62)\n'
                 'broken.loc[broken.sample(frac=0.3, random_state=0).index, "income_k"] = np.nan  # pipeline quebrado: renda nula\n'
                 'dq = mon.data_quality(broken, policy)\n'
                 'print("qualidade:", dq["status"], "· falhando:", dq["failing"])\n'
                 'print("ação sugerida:", mon.suggested_action(dq, {"level": "OK"}, {}, policy))'),
        ("md", "Com a entrada quebrada, a ação é corrigir o pipeline (ou fazer rollback), **não** retreinar. Um retreino "
               "com dados quebrados aprenderia o defeito."),
        ("code", 'shifted = syn.history(range(3, 6), 2000, 63, lambda mo: syn.Regime(shift={"utilization": (1.0, 0.15)}))\n'
                 'w = mon.window(ref, shifted, as_of=40, policy=policy)\n'
                 'print("qualidade:", w["data_quality"]["status"], "· estabilidade:", w["stability"]["level"],\n'
                 '      "· desempenho:", w["performance"]["status"], "· ação:", w["action"])'),
        ("md", "**Checklist de incidente:** (1) contagens, nulos, faixas, schema; (2) mudança de versão/deploy; "
               "(3) latência e erros; (4) só então PSI e desempenho por safra. **Pergunta:** *como separar drift de "
               "incidente?*"),
    ],
    "09_challenger_rollback": [
        ("md", header("09", "Challenger, shadow e rollback", "SIMULADO (registry em pasta temporária)",
                      ["comparar champion e challenger em shadow",
                       "ver a revisão vencida bloquear a promoção e não o rollback",
                       "ver o registry recusar o champion público pendente"], "§4.16")),
        ("code", SETUP + "\nimport tempfile\nfrom datetime import date, timedelta\nfrom cloud360 import mlops_registry as reg\n"
                         "from cloud360.credit_risk import governance as gov"),
        ("code", 'today = date(2027, 1, 15)\n'
                 'tmp = tempfile.TemporaryDirectory()\n'
                 'g = gov.Governed(pathlib.Path(tmp.name) / "registry", reg.Signer(), review_days=30)\n'
                 'hold = syn.history(range(6, 8), 1500, 71)\n'
                 'holdout = list(zip(syn.records(hold), hold[syn.TARGET].tolist()))\n'
                 'v1 = g.register("1.0.0", dict(syn.scoring_core.COEFFICIENTS), {"source": "notebook"})\n'
                 'g.approve(v1, gov.LAB_APPROVER, today, "independent review of holdout gate and calibration")\n'
                 'g.promote(g.registry.gate(v1, holdout), today)\n'
                 'from sklearn.linear_model import LogisticRegression\n'
                 'fit = syn.history(range(0, 6), 2000, 72)\n'
                 'lr = LogisticRegression(max_iter=2000).fit(fit[syn.FEATURES], fit[syn.TARGET])\n'
                 'coef = {"intercept": float(lr.intercept_[0]), **{f: float(c) for f, c in zip(syn.FEATURES, lr.coef_[0])}}\n'
                 'y = hold[syn.TARGET].to_numpy()\n'
                 'for name, p in (("champion 1.0.0", syn.champion_pd(hold)), ("challenger 1.1.0 (shadow)", syn.champion_pd(hold, coef))):\n'
                 '    c = m.calibration(y, p); print(f"{name:<26} AUC {m.auc(y, p):.4f} · O/E {c[\'o_e\']:.3f} · ECE {c[\'ece\']:.4f}")'),
        ("code", 'v2 = g.register("1.1.0", coef, {"source": "notebook refit"})\n'
                 'g.approve(v2, gov.LAB_APPROVER, today, "challenger reviewed in shadow against the champion")\n'
                 'decision = g.registry.gate(v2, holdout)\n'
                 'print("gate técnico:", decision["passed"], decision["reasons"])\n'
                 'try:\n'
                 '    g.promote(decision, today + timedelta(days=45))\n'
                 'except reg.Rejected as error:\n'
                 '    print("promoção com revisão vencida:", error.reason)\n'
                 'if decision["passed"]:\n'
                 '    g.promote(decision, today + timedelta(days=5)); print("champion:", g.registry.champion())\n'
                 '    print("rollback (revisão vencida não impede):", g.rollback("incident drill", today + timedelta(days=400)))'),
        ("code", 'events = [e["event"] for e in g.registry._entries()]\n'
                 'print(pd.Series(events).value_counts().to_dict())\n'
                 'print("trilha encadeada verificada:", g.registry.verify_chain())'),
        ("code", 'from cloud360.credit_risk import riskcredit as rc\n'
                 'try:\n'
                 '    out = gov.riskcredit_refusal(rc.Champion(), reg.Signer(), pathlib.Path(tmp.name) / "public")\n'
                 '    print("RiskCredit no registry do laboratório:", out["refused_reason"], "· status:", out["approval_status_after"])\n'
                 'except rc.SourceError as error:\n'
                 '    print("BLOCKED:", type(error).__name__)'),
        ("md", "**Pergunta:** *por que não promover champion HIGH?* Gate técnico não é aprovação humana."),
    ],
    "10_interview_walkthrough": [
        ("md", header("10", "Roteiro de entrevista e conferência dos gabaritos", "SIMULADO (aritmética) e HISTÓRICO (evidência indexada)",
                      ["conferir por código os gabaritos dos 14 exercícios do guia §8",
                       "ler a última execução da prova pela mesma view do dashboard"], "§7 e §8")),
        ("code", SETUP),
        ("code", 'checks = {\n'
                 '    "1 EL": (0.08 * 0.60 * 10_000, 480),\n'
                 '    "2 PD 12m": (round(1 - 0.99 ** 12, 4), 0.1136),\n'
                 '    "3 PD mensal": (round(1 - 0.8 ** (1 / 12), 4), 0.0184),\n'
                 '    "4 WoE": (round(np.log(0.05 / 0.10), 3), -0.693),\n'
                 '    "4 IV": (round((0.05 - 0.10) * np.log(0.05 / 0.10), 4), 0.0347),\n'
                 '    "5 PSI": (round(sum((a - e) * np.log(a / e) for e, a in [(0.2, 0.1), (0.3, 0.3), (0.5, 0.6)]), 3), 0.088),\n'
                 '    "6 score 100:1": (round(600 - 20 / np.log(2) * np.log(50) + 20 / np.log(2) * np.log(100)), 620),\n'
                 '    "6 PD em 600": (round(1 / 51, 4), 0.0196),\n'
                 '    "7 Bayes": (round(0.04 / (0.04 + 0.095), 3), 0.296),\n'
                 '    "8 maus aprovados": (round(60 / 700, 4), 0.0857),\n'
                 '    "9 cutoff": (round(1200 / 7200, 4), 0.1667),\n'
                 '    "10 DP": (round(np.sqrt(1000 * 0.02 * 0.98), 2), 4.43),\n'
                 '    "11 O/E": (0.05 / 0.04, 1.25),\n'
                 '    "12 Brier": (round((0.1 ** 2 + 0.2 ** 2) / 2, 3), 0.025),\n'
                 '    "13 Gini": (round(2 * 0.78 - 1, 2), 0.56),\n'
                 '    "14 Var": (round(0.1 * 0.9, 2), 0.09),\n'
                 '}\n'
                 'bad = {k: v for k, v in checks.items() if abs(v[0] - v[1]) > 1e-9}\n'
                 'print("gabaritos conferidos:", len(checks) - len(bad), "/", len(checks), "· divergentes:", bad)'),
        ("code", 'from cloud360 import platform\n'
                 'view = platform.credit_risk_view()\n'
                 'print("estado:", view["state"])\n'
                 'if view["state"] == "HISTORICAL_EVIDENCE":\n'
                 '    print("execução:", view["run_id"], "·", view["status"])\n'
                 '    display(pd.DataFrame(view["scenarios"])[["id", "status", "title"]])\n'
                 '    print("champion:", view["champion"])'),
        ("md", "**Ensaio final:** responda em voz alta as perguntas 1, 2, 3, 7, 16 e 20 do guia §7 em até 90 s cada; "
               "depois a demo de 10 minutos do `PUBLIC_DEMO_SCRIPT.md`."),
    ],
}


def build(only: str | None = None) -> list[Path]:
    import nbformat

    OUT.mkdir(parents=True, exist_ok=True)
    written = []
    for name, cells in NOTEBOOKS.items():
        if only and not name.startswith(only):
            continue
        nb = nbformat.v4.new_notebook()
        nb.metadata = {"kernelspec": {"name": "python3", "display_name": "Python 3 (3.10)", "language": "python"},
                       "language_info": {"name": "python"}}
        nb.cells = [nbformat.v4.new_markdown_cell(src) if kind == "md" else nbformat.v4.new_code_cell(src)
                    for kind, src in cells]
        path = OUT / f"{name}.ipynb"
        nbformat.write(nb, path)
        written.append(path)
    return written


def output_text(nb) -> str:
    """Decoded text of every output (streams, text/plain, html, tracebacks); images are skipped."""
    parts = []
    for cell in nb.cells:
        for out in cell.get("outputs", []):
            parts.append(out.get("text", "") if isinstance(out.get("text", ""), str) else "".join(out["text"]))
            data = out.get("data", {})
            for mime in ("text/plain", "text/html"):
                value = data.get(mime, "")
                parts.append(value if isinstance(value, str) else "".join(value))
            parts.extend(out.get("traceback", []))
    return "\n".join(parts)


def execute(paths: list[Path]) -> dict:
    import nbformat
    from nbclient import NotebookClient

    from cloud360.credit_risk_proof import privacy_findings

    results = {}
    for path in paths:
        nb = nbformat.read(path, as_version=4)
        client = NotebookClient(nb, timeout=900, kernel_name="python3", resources={"metadata": {"path": str(OUT)}})
        try:
            client.execute()
            status = "PASS"
        except Exception as error:  # keep the partial outputs; the failure is a result
            status = f"FAIL: {type(error).__name__}"
        leaks = privacy_findings(output_text(nb))
        if leaks:
            status = f"FAIL: privacy {leaks}"
            for cell in nb.cells:
                if cell.cell_type == "code":
                    cell.outputs = []
        for cell in nb.cells:
            cell.get("metadata", {}).pop("execution", None)
        nbformat.write(nb, path)
        results[path.name] = status
        print(f"[{status}] {path.name}", flush=True)
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--only")
    args = parser.parse_args(argv)
    paths = build(args.only)
    print(f"{len(paths)} notebook(s) em notebooks/credit_risk/")
    if not args.execute:
        return 0
    from datetime import datetime, timezone
    from hashlib import sha256
    import json
    import subprocess
    from uuid import uuid4

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = execute(paths)
    git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()
    record = {"run_id": f"cloud360-credit-notebooks-{uuid4().hex[:12]}", "started_utc": started,
              "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "status": "PASS" if all(v == "PASS" for v in results.values()) else "FAIL",
              "source_commit": git("rev-parse", "HEAD"), "worktree_dirty": bool(git("status", "--porcelain")),
              "scope": "build + local execution of the ten study notebooks (nbclient, python3 kernel)",
              "results": results, "sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in paths},
              "real_cloud_spend_brl": 0}
    evidence = ROOT / "_private/cloud360/evidence/credit_risk_notebooks"
    evidence.mkdir(parents=True, exist_ok=True)
    out = evidence / f"{record['run_id']}.json"
    out.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    print(record["run_id"], record["status"], out.relative_to(ROOT).as_posix())
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
