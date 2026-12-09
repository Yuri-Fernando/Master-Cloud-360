# Matriz de integração · Credit Risk Lifecycle Lab

Pins verificados localmente em [REPO_PIN_PROOF.public.json](REPO_PIN_PROOF.public.json) (`tools/repo_pins.py`;
os pins remotos não foram consultados: `PIN_REMOTE_NOT_CHECKED`). Reúso autorizado pelo dono para os próprios
repositórios (marcador `owner_reuse` em `ecosystem/repos.json`). Só o ArgusAI tem arquivo LICENSE no pin.

| Repositório (pin) | O que o laboratório usa | Como | Estado | Evidência / teste |
|---|---|---|---|---|
| RiskCredit `6f9f0cb8` | model card, feature schema, métricas reportadas, 25 golden samples, XGBoost JSON nativo, CSV UCI, `governance/approval_record.json` | leitura de bytes no pin (`riskcredit.Pinned`); nada copiado | **INTEGRATED** (avaliação offline) | E00, E07, E10, E12, E13; `RiskCreditAdapter` |
| Credit Score AWS `38b92b1f` | `src/mlops/features.py` (engenharia de features), `src/mlops/contract.py` (`FeatureContract`), cópia servida do modelo | bytes no pin; exige igualdade com o modelo do RiskCredit | **INTEGRATED** (contrato e paridade) | E04; `test_refuses_when_served_bytes_differ` |
| IFRS17_Risk `b0640bc` | `summary.json` e `lifetime_pd_benchmark.csv` como painel de referência | bytes no pin; população separada, não somada | **REFERENCE** | E09 (`ifrs17_panel`) |
| Master Cloud 360 (este) | `mlops_registry`, `serverless/scoring_core` (validador e coeficientes v1.0.0), `contracts/validate`, `platform`, dashboard | import direto | **INTEGRATED** | E10, E11; `test_platform`, `test_credit_risk_lab` |
| ThemisAI `fc69a8e` | padrão de governança de IA | já integrado em outra prova do Cloud 360 (`themis_proof`); não usado por este laboratório | NOT_USED_HERE | índice `themis*` |
| ArgusAI `beffdbb`, RetentIQ `de1dc2a` (pin `80a10a5c`), Churn `3ce2fe0`, OmniMind | padrões de monitoramento/retenção citados no material de estudo | sem integração de código nesta etapa (evita expansão de escopo) | NOT_USED_HERE | — |
| Repositório privado de consultoria | só estudo privado: errata de métodos | leitura de **código** (nunca dados) em modo somente leitura | **PRIVATE_STUDY_ONLY** | errata privada, fora do Git |

## Achados de integração (abertos ou tratados)

| Achado | Tratamento |
|---|---|
| Card `riskcredit-pd-12m` com alvo de mês seguinte | manifesto do laboratório declara `horizon_months: 1`; E00 registra o achado; sem alterar upstream |
| Champion escolhido no conjunto de teste em que é reportado | E00 `PASS_WITH_FINDINGS`; recomendação de holdout intocado em [AUDIT_CREDIT_RISK_COMPARATIVE.md](AUDIT_CREDIT_RISK_COMPARATIVE.md) |
| `artifact_sha256` do card é o hash do `model.tar.gz`, não do JSON | o adaptador registra os dois hashes; export do E00 confere o tar.gz contra o card |
| HEAD do Credit Score à frente do pin, com arquivos não rastreados | flags `HEAD_AHEAD_OF_PIN`/`DIRTY`; o laboratório lê só o pin, então não é afetado |
| shap 0.49 não lê `base_score` serializado pelo xgboost 3.2 | correção com escopo (só durante o carregamento) em `explain._ScalarBaseScore`; aditividade conferida contra a margem do booster |
