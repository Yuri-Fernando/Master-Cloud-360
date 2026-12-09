# Contratos de dados · Credit Risk Lifecycle Lab

Todos em `contracts/` (JSON Schema, validados por `contracts/validate.py`). Nenhum evento carrega features
brutas nem identificador de cliente: só um `request_id` pseudônimo e um `trace_id` derivado por hash.

## `credit_prediction_event.v1` · uma decisão simulada

| Campo | Tipo | Significado |
|---|---|---|
| `request_id` | string | identificador pseudônimo da proposta |
| `event_time`, `feature_as_of` | string (AAAA-MM) | quando decidiu e a data *as of* das features (point-in-time) |
| `model_version` | string | `lab-scorecard-<versão>` servido pelo registry |
| `pd`, `pd_horizon_months` | número, inteiro | PD **com o horizonte explícito** (12) |
| `policy_version` | string | versão da política de cutoff |
| `decision` | enum | `APPROVE_SIMULATED`, `REFUSE_SIMULATED`, `REJECTED_INVALID_INPUT` |
| `quality_flags` | array | ex.: `invalid_input` (lote recusado pelo validador, sem score parcial) |
| `trace_id` | string | hash para correlacionar com log/observabilidade |

Produzido por `serving.prediction_event` / `serve_month`. Teste: `Serving.test_events_carry_no_features_and_validate`.

## `credit_outcome_event.v1` · o label quando (e se) ele existe

| Campo | Tipo | Significado |
|---|---|---|
| `observation_month`, `maturity_month` | string | início da janela e fim (início + 12) |
| `event_month` | string ou null | mês do default, se observado |
| `status` | enum | `MATURED`, `DEFAULTED_EARLY`, `UNKNOWN`, `CENSORED` |
| `label` | 0, 1 ou **null** | null enquanto a janela está aberta; **nunca 0 por falta de informação** |
| `origin` | enum | `synthetic_replay` |

Produzido por `serving.outcome_events`. Teste: `Serving.test_outcome_events_unknown_label_is_null`; cenário E05.

## `credit_monitoring_window.v1` · uma janela de monitoramento

Campos: `model_version`, `reference_months`, `current_months`, `as_of_month`, `n`, `mean_pd`,
`data_quality` (missing/fora de faixa/duplicados), `stability` (PSI por feature e do score, com `reliable`),
`performance` (`NOT_YET_MATURED`, `INSUFFICIENT_EVENTS`, `OK` ou `ALERT` com motivos), `action`, `policy_version`.
Produzido por `monitoring.window` seguindo `cloud360/credit_risk/MODEL_MONITORING_POLICY.yaml`. Testes:
`Monitoring.*` (inclui "toda chave da política é lida pelo código").

## `credit_model_manifest.v1` · o que é cada modelo

Campos obrigatórios: `model_id`, `family`, `version`, `target_definition`, `horizon_months`, `intended_use`,
`dataset_origin`, `dataset_hash`, `feature_schema_hash`, `artifact_hash`, `approval_status`
(`PendingManualApproval`, `LabApproved`, `Rejected`, `Retired`), `risk_tier` (`LOW`, `LIMITED`, `HIGH`,
`PROHIBITED`), `owner`, `evidence`. Opcionais: `signer_id`, `review_due`, `training_run_id`, `cohort`.

Emitido pela prova (`scenarios.model_manifests`) para:
- o champion RiskCredit **como encontrado**: `PendingManualApproval`, `HIGH`, `horizon_months: 1` (o alvo real é o
  mês seguinte, apesar do nome `pd-12m`);
- cada versão `lab-scorecard`: `LabApproved` só se houver aprovação independente registrada, `LIMITED`, 12 meses.

Teste: `RiskCreditAdapter.test_model_manifests_match_contract_and_keep_champion_pending`; check
`model_manifests_match_contract`.

## Contrato de entrada do RiskCredit (upstream, não alterado)

O `FeatureContract` do Credit Score é carregado dos bytes do pin (`serving.contract_from_pin`). No E04, seis
entradas inválidas (campo ausente, atributo excluído, tipo string, NaN, fora de faixa, status não inteiro) foram
recusadas com código, **sem ecoar o valor**; a troca de ordem das colunas não alterou a PD.
