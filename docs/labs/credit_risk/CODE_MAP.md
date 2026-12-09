# Mapa de código · arquivo → conceito → teste → evidência

| Arquivo · função | Conceito | Teste | Evidência |
|---|---|---|---|
| `cloud360/credit_risk/metrics.py` · `auc`, `gini`, `ks`, `average_precision` | discriminação; KS em valores únicos (empates) | `test_credit_metrics` (igual ao sklearn; invariância de empates) | E00, E02 |
| `metrics.py` · `brier`, `log_loss`, `ece`, `calibration_line`, `observed_expected` | calibração (Brier, ECE, O/E, reta logit) | `test_credit_metrics` | E03, E10 |
| `metrics.py` · `paired_bootstrap`, `bootstrap_ci` | IC e comparação pareada | `test_credit_metrics` | E00, E08 |
| `metrics.py` · `reference_edges`, `bucket`, `psi`, `psi_categorical`, `psi_level` | estabilidade com bins da referência, ±∞, missing, suavização | N(0,1)×N(1,1); permutação; missing | E01, E02, E05 |
| `metrics.py` · `woe_iv`, `woe_transform` | WoE/IV com bins congelados | sinal, monotonicidade, classe única | notebook 02 |
| `metrics.py` · `hazard_to_horizon` | conversão de horizonte de PD | `test_credit_metrics` | E09 |
| `riskcredit.py` · `Pinned`, `Champion`, `dataset`, `v3_split`, `evaluate`, `selection_audit` | leitura nos pins, paridade de bytes, avaliação offline, winner's curse | `RiskCreditAdapter` | E00, E13 |
| `explain.py` · `Explainer`, `global_importance`, `local_reasons`, `explanation_drift`, `plots` | SHAP (aditividade, base em log-odds, estabilidade) | `test_shap_additivity_and_feature_order` | E00, E07; `figures/` |
| `synthetic.py` · `Regime`, `cohort`, `history`, `labels_as_of`, `champion_pd` | dados sintéticos com regimes; maturidade | `Synthetic` | E01–E06 |
| `monitoring.py` · `data_quality`, `stability`, `performance`, `suggested_action`, `window` | monitoramento por política; `NOT_YET_MATURED` | `Monitoring` | E01–E05 |
| `MODEL_MONITORING_POLICY.yaml` | limiares versionados (PSI 0,10/0,25; AUC ≥ 0,68; O/E [0,85; 1,15]; ECE ≤ 0,03; AIR 0,80; revisão 180 dias) | `test_every_policy_section_is_read_by_code` | todas as janelas |
| `financial.py` · `expected_loss`, `ead_revolving`, `cutoff_curve`, `decompose_el_change` | EL no mesmo horizonte; cutoff econômico; decomposição | prova | E09 |
| `financial.py` · `portfolio_loss_distribution`, `kupiec_pof`, `ifrs17_panel` | Vasicek (VaR/ES), backtest de VaR, referência ECL | prova | E09 |
| `governance.py` · `Governed.register/approve/promote/rollback`, `riskcredit_refusal` | segregação de funções, revisão vencida, rollback autorizado, recusa do champion público | `Governance`, `test_lab_registry_refuses_the_public_champion` | E10, E11 |
| `serving.py` · `contract_from_pin`, `prediction_event`, `serve_month`, `outcome_events`, `log_line` | serving validado, eventos por contrato, log sem features | `Serving` | E04, E05 |
| `scenarios.py` · `Lab.e00…e13`, `model_manifests`, `run` | os 14 experimentos e os manifestos | prova + `test_model_manifests_…` | `SCENARIO_RESULTS.json` |
| `cloud360/credit_risk_proof.py` | execução com rede bloqueada, privacidade, evidência SHA-256 | checks da prova | índice `credit_risk_2026_12_08` |
| `cloud360/platform.py` · `credit_risk_view`; `dashboard.py` rota `/api/v1/credit-risk`; `web/app.js` · `creditRiskSection` | leitura da evidência para o dashboard e MCP | `PlatformView`, `test_platform` | seção *Crédito* |
| `cloud360/mlops_registry.py` (existente) | registry assinado com trilha encadeada | `test_mlops` | E10, E11 |
| `tools/repo_pins.py` | prova local de pins | `test_repo_pins` | `repo_pins_2026_12_08` |
