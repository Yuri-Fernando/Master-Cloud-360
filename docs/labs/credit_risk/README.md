# Credit Risk Lifecycle Lab

Ciclo de vida de um modelo de risco de crédito **já implantado**, dentro do Master Cloud 360: avaliação do modelo
congelado, labels atrasados, drift, SHAP, impacto financeiro, governança, challenger e rollback. Local, offline,
custo R$ 0. Dados públicos (UCI Taiwan 2005, nos pins do RiskCredit) e sintéticos.

| Comece por | Para |
|---|---|
| material de estudo local, fora do repositório público | estudar e defender cada conceito (34 perguntas, exercícios, SQL, plano de 5 dias) |
| [PUBLIC_DEMO_SCRIPT.md](PUBLIC_DEMO_SCRIPT.md) | demonstração de 2, 10 e 30 minutos |
| [MODEL_HEALTH_REPORT.md](MODEL_HEALTH_REPORT.md) · [SCENARIO_RESULTS.json](SCENARIO_RESULTS.json) | resultados E00–E13 da última prova (gerados) |
| [ARCHITECTURE.md](ARCHITECTURE.md) | ADR, componentes, fronteiras e fluxo |
| [INTEGRATION_MATRIX.md](INTEGRATION_MATRIX.md) · [REPO_PIN_PROOF.public.json](REPO_PIN_PROOF.public.json) | o que é reutilizado de cada repositório e em qual pin |
| [DATA_CONTRACTS.md](DATA_CONTRACTS.md) | eventos de predição e de label, janela de monitoramento, manifesto de modelo |
| [CODE_MAP.md](CODE_MAP.md) | arquivo → conceito → teste → evidência |
| [AUDIT_CREDIT_RISK_COMPARATIVE.md](AUDIT_CREDIT_RISK_COMPARATIVE.md) | antes × depois, achados do RiskCredit, Definition of Done |
| [OWNER_DECISIONS.md](OWNER_DECISIONS.md) | o que depende de autorização do dono |
| [P0_RESOLUTION.md](P0_RESOLUTION.md) · [patch RiskCredit](../../patches/riskcredit/README.md) | fechamento de E00/E08/E09/E12, maldição do vencedor medida, serving isolado, hipóteses H1–H3 |
| [`notebooks/credit_risk/`](../../../notebooks/credit_risk/) | notebooks 01–09 executados localmente |

```powershell
py -3.10 -B -m cloud360.credit_risk_proof                    # prova E00–E13 (≈ 4 min, rede bloqueada)
py -3.10 -B -m cloud360.credit_risk.notebooks --execute      # gera e executa os notebooks (≈ 2 min)
py -3.10 -B -m unittest cloud360.tests.test_credit_metrics cloud360.tests.test_credit_risk_lab
```

Dois objetos, nunca misturados: o champion público do RiskCredit (só avaliação offline; `PendingManualApproval`,
risco HIGH, recusado pelo registry) e a família sintética `lab-scorecard` (a única servida, aprovada por
identidade de laboratório, promovida e revertida). Nenhum dado de cliente real.
