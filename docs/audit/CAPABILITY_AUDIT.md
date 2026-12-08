# Auditoria de capacidades e segurança · Cloud 360

Gerado por [`tools/capability_audit.py`](../../tools/capability_audit.py) · execução `cloud360-capability-audit-afaded5f6b3e` · commit `99d199b` · veredito **PASS_WITH_FINDINGS**.

Este relatório diz, para cada módulo, se ele é real, emulado ou sintético, e se a prova dele foi reexecutada. Ele não inventa nada: cada linha sai do registro de módulos, do índice de evidências, dos arquivos de evidência conferidos pelo SHA-256 e da última reexecução local.

## Resumo

| Item | Valor |
|---|---|
| Módulos | 46 |
| Classificação | Simulado 18 · Sob demanda 14 · Emulado 7 · Infraestrutura real ativa 3 · Nuvem real desligada após validação 2 · Evidência histórica de execução real 2 |
| Natureza dos dados | not_applicable 20 · real 6 · synthetic 20 |
| Integração | 0 quebradas, 26 lacunas, 0 órfãos |
| Artefatos de evidência | OK 297 |
| Reexecução local | 23/24 PASS; FAIL: rag_proof |
| Segredos em arquivos rastreados e no histórico | 0 |
| Arquivos sensíveis rastreados | 0 |

## Achados e limites conhecidos

- **RAG.** `cloud360-pr24-rag-6abb39cc6be6` FAIL em `omnimind_never_answers_from_wrong_source`. O corpus cresceu: o commit 0240ed3 (FINOPS.md) entrou 18 min depois do último PASS e trouxe a frase 'Um Lambda real teria cold start, e o runtime Python...'. O backend de comparação só vetorial (OmniMind fixado) deixa SERVERLESS_LAB_A.md fora do top-3 e responde a pergunta lambda_runtime com FINOPS.md. O caminho governado (híbrido BM25 + OmniMind) seguiu com hit@3 1,0 e acurácia 1,0 no mesmo run. A checagem não foi afrouxada. O backend só vetorial fica como comparação com regressão conhecida; o agente usa o híbrido.
- **Floci.** `aws.container-registry` sem suporte no emulador: O ECR do Floci usa um registro de apoio iniciado pelo socket do Docker; o floci-aws do laboratório não tem socket (por política). Criar e descrever funcionaram.
- **Floci.** `aws.resource-management` sem suporte no emulador: O Floci só aceita grupos de reserva de capacidade; grupos por consulta de tags não são emulados.
- **VPS Oracle.** Coolify publica 8000/6001/6002 em 0.0.0.0; o Docker contorna o UFW e só a Security List da OCI bloqueia. Reportado, não alterado.
- **Catálogo.** A carga canônica v2 continua bloqueada: o arquivo fonte não está no disco. O painel usa o catálogo v1 com as provas de hoje (CURRENT_V1).
- **Integração.** Lacunas por desenho: api 13, evidence 2, mcp_ready 5, observability 5, tests 1. São ferramentas offline e provas sem rota de API, além de registros históricos da AWS sem teste executável.
- **Falhou e foi corrigido.** `cloud360-aiops-vps-drill-f92f9fb5db5c`: EWMA e MAD marcaram o disco plano em 26 % como anômalo e o RCA culpou o host durante a queda da vitrine. Correção: sinais de saturação só contam com valor >= 50 % do limite (EFFECT_FLOOR). O replay da mesma janela e o segundo simulado passaram.
- **Falhou e foi corrigido.** `cloud360-oracle-verify-f88e07a4b8b5`: logs_in_existing_loki = 0: consulta feita antes da primeira ingestão do Alloy; a verificação seguinte achou 105 linhas
- **Falhou e foi corrigido.** `cloud360-floci-sweep-faf9239b23e6`: ECR e Resource Groups marcados FAILED; eram limites do emulador. Classificação corrigida pela mensagem do emulador e pela falta do socket.
- **Falhou e foi corrigido.** `cloud360-floci-sweep-82dbab0209bd`: Erro operacional: rodou junto com o lb_proof no mesmo projeto Compose e a rede conflitou. Provas do laboratório rodam uma de cada vez.
- **Falhou e foi corrigido.** `cloud360-floci-sweep-4c212c040940`: Esperar 40 s pelo registro do ECR não resolve: ele nunca sobe sem o socket.

Os dados de clientes, eventos de AIOps, caos e carga são sintéticos. As nuvens AWS, Google Cloud e Azure subiram de verdade em 08/12/2026 e foram destruídas com verificação de zero; só a VPS Oracle fica no ar. Nada aqui é métrica de produção.

## Módulos

| Módulo | Classificação | Dados | Ambientes | Estado | Evidência (artefatos) | Reexecução |
|---|---|---|---|---|---|---|
| `catalog` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr04: OK 4 | — |
| `inventory` | Emulado | not_applicable | local, Floci AWS, Floci Azure, Floci GCP, Floci OCI | EMULATOR_API | pr04: OK 4; pr20: OK 2 | — |
| `sandbox` | Emulado | not_applicable | local, Floci AWS, Floci Azure, Floci GCP, Floci OCI | EMULATOR_API | pr02: OK 8; pr03: OK 3; pr20: OK 2 | — |
| `provider_storage` | Emulado | not_applicable | local, Floci AWS, Floci Azure, Floci GCP, Floci OCI | EMULATOR_API | pr02: OK 8; pr20: OK 2 | — |
| `provider_pubsub` | Emulado | not_applicable | local, Floci GCP | EMULATOR_API | pr03: OK 3 | — |
| `provider_queue_oci` | Emulado | not_applicable | local, Floci OCI | EMULATOR_API | pr20: OK 2 | — |
| `provider_aws_data` | Emulado | not_applicable | local, Floci AWS | EMULATOR_API | pr31: OK 3; floci_sweep_2026_12_08: OK 1 | aws_data_proof PASS |
| `customer_activity` | Simulado | synthetic | local | LOCALLY_TESTED | pr06: UNKNOWN; pr07: OK 2; pr08: PASS; pr16: OK 2 | — |
| `customer360` | Simulado | synthetic | local | LOCALLY_TESTED | pr12: PASS; pr16: OK 2 | — |
| `activity_stream` | Simulado | synthetic | local | LOCALLY_TESTED | pr18: OK 1 | activity_stream_proof PASS |
| `incremental_sql` | Simulado | synthetic | local | LOCALLY_TESTED | pr13: PASS | — |
| `postgres_dbre` | Simulado | synthetic | local | LOCALLY_TESTED | pr14: PASS; pr17: OK 2 | flyway_proof PASS, postgres_proof PASS |
| `iac_postgres` | Emulado | not_applicable | local, Floci AWS | EMULATOR_API | pr17: OK 2 | iac_proof PASS |
| `model_manifest` | Simulado | synthetic | local | LOCALLY_TESTED | pr09: PASS | — |
| `mlops_registry` | Simulado | synthetic | local | LOCALLY_TESTED | pr21: OK 3 | mlops_proof PASS |
| `governance_gate` | Simulado | synthetic | local | LOCALLY_TESTED | pr10: PASS | themis_proof PASS |
| `image_scan` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr32: OK 3 | — |
| `mcp_readonly` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr11: PASS | mcp_readonly_proof PASS |
| `dashboard` | Infraestrutura real ativa | real | local, nuvem real ativa | LOCALLY_TESTED | pr05: PASS; pr08: PASS; pr16: OK 2 | dashboard_ui_proof PASS |
| `telemetry` | Infraestrutura real ativa | real | local, nuvem real ativa | LOCALLY_TESTED | pr15: OK 17 | — |
| `tracing` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr16: OK 2 | — |
| `workload` | Simulado | synthetic | local | LOCALLY_TESTED | pr15: OK 17; pr16: OK 2 | — |
| `serverless_lab` | Nuvem real desligada após validação | synthetic | local, Floci AWS, nuvem real desligada, evidência histórica | LOCAL_RUNTIME | pr19: OK 1 | serverless_proof PASS |
| `load_balancer_lab` | Simulado | synthetic | local | LOCAL_RUNTIME | pr22: OK 8 | lb_proof PASS |
| `k8s_lab` | Simulado | synthetic | local | LOCAL_RUNTIME | pr29: OK 7 | k8s_proof PASS |
| `ci_pipeline` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr30: OK 5 | — |
| `multi_tenant_lab` | Simulado | synthetic | local | LOCAL_RUNTIME | pr23: OK 5 | tenant_proof PASS |
| `governed_rag` | Simulado | synthetic | local | LOCALLY_TESTED | pr24: OK 16 | rag_proof FAIL |
| `chaos_lab` | Simulado | synthetic | local | LOCALLY_TESTED | pr25: OK 4 | chaos_proof PASS |
| `finops_lab` | Simulado | synthetic | local | LOCALLY_TESTED | pr26: OK 4 | finops_proof PASS |
| `bi_lab` | Simulado | synthetic | local | LOCALLY_TESTED | pr27: OK 4 | bi_proof PASS |
| `market_matrix` | Sob demanda | real | local | LOCALLY_TESTED | pr28: OK 6 | — |
| `loadgen` | Simulado | synthetic | local | LOCALLY_TESTED | pr15: OK 17 | capacity_proof PASS |
| `observability_stack` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 17; pr16: OK 2 | observability_proof PASS |
| `aiops` | Evidência histórica de execução real | synthetic | local, evidência histórica | LOCALLY_TESTED | pr15: OK 17; aiops_vps_2026_12_08: OK 6 | aiops_evaluation PASS |
| `aiops_drift` | Simulado | synthetic | local | LOCALLY_TESTED | pr34: OK 2 | drift_proof PASS |
| `lab_runtime` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 17 | — |
| `storage_manager` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 17 | — |
| `platform_registry` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 17 | — |
| `context_ingest` | Sob demanda | not_applicable | local | LOCALLY_TESTED | session: UNKNOWN | — |
| `jarvis_workspace` | Sob demanda | not_applicable | local | LOCALLY_TESTED | jarvis: UNKNOWN | — |
| `ecosystem_repos` | Sob demanda | not_applicable | local | DOCUMENTED | — | — |
| `mcp_real_profiles` | Sob demanda | not_applicable | local, nuvem real desligada | REAL_CONNECTION_PENDING | pr11: PASS | — |
| `aws_real_records` | Evidência histórica de execução real | real | evidência histórica | AWS_REAL_HISTORICAL | — | — |
| `live_clouds` | Nuvem real desligada após validação | real | local, Floci AWS, nuvem real desligada, evidência histórica | E2E_VALIDATED | clouds_live_2026_12_08: OK 17 | aws_deploy_floci PASS, gcp_deploy_local PASS, azure_deploy_local PASS |
| `oracle_showcase` | Infraestrutura real ativa | real | nuvem real ativa | E2E_VALIDATED | oracle_showcase_2026_12_08: OK 9 | — |

`ABSENT` quer dizer que o arquivo de evidência fica em `_private/` (fora do git) e não está nesta máquina. `OK` quer dizer que o arquivo existe e o SHA-256 confere com o índice.

## Reexecução local de todas as provas

| Prova | Resultado | Duração (s) | Início (UTC) |
|---|---|---|---|
| `activity_stream_proof` | PASS | 290 | 2026-12-08T06:00:13+00:00 |
| `aiops_evaluation` | PASS | 56 | 2026-12-08T06:25:32+00:00 |
| `aws_data_proof` | PASS | 33 | 2026-12-08T06:05:47+00:00 |
| `aws_deploy_floci` | PASS | 256 | 2026-12-08T06:26:28+00:00 |
| `azure_deploy_local` | PASS | 13 | 2026-12-08T06:31:13+00:00 |
| `bi_proof` | PASS | 316 | 2026-12-08T06:46:03+00:00 |
| `capacity_proof` | PASS | 114 | 2026-12-08T06:06:35+00:00 |
| `chaos_proof` | PASS | 189 | 2026-12-08T06:14:32+00:00 |
| `dashboard_ui_proof` | PASS | 20 | 2026-12-08T06:31:26+00:00 |
| `drift_proof` | PASS | 75 | 2026-12-08T06:24:17+00:00 |
| `finops_proof` | PASS | 101 | 2026-12-08T06:17:40+00:00 |
| `flyway_proof` | PASS | 122 | 2026-12-08T05:51:01+00:00 |
| `gcp_deploy_local` | PASS | 28 | 2026-12-08T06:30:45+00:00 |
| `iac_proof` | PASS | 429 | 2026-12-08T05:53:04+00:00 |
| `k8s_proof` | PASS | 289 | 2026-12-08T06:19:27+00:00 |
| `lb_proof` | PASS | 161 | 2026-12-08T06:43:21+00:00 |
| `mcp_readonly_proof` | PASS | 6 | 2026-12-08T05:50:46+00:00 |
| `mlops_proof` | PASS | 4 | 2026-12-08T06:06:19+00:00 |
| `observability_proof` | PASS | 419 | 2026-12-08T06:36:22+00:00 |
| `postgres_proof` | PASS | 15 | 2026-12-08T06:51:59+00:00 |
| `rag_proof` | FAIL | 149 | 2026-12-08T06:12:02+00:00 |
| `serverless_proof` | PASS | 43 | 2026-12-08T06:05:04+00:00 |
| `tenant_proof` | PASS | 179 | 2026-12-08T06:09:03+00:00 |
| `themis_proof` | PASS | 12 | 2026-12-08T05:50:34+00:00 |

## Catálogo de serviços: nível de prova

Fonte: CURRENT_V1 · 232 serviços.

| Nível | Serviços |
|---|---|
| Real ativo agora | 1 |
| Real validado e desligado | 8 |
| Plano de dados provado no emulador | 17 |
| Plano de controle provado no emulador | 4 |
| Mesmo artefato provado em contêiner local | 0 |
| Padrão provado com equivalente open source local | 47 |
| Sem prova | 155 |

| Provedor | Real ativo agora | Real validado e desligado | Plano de dados provado no emulador | Plano de controle provado no emulador | Mesmo artefato provado em contêiner local | Padrão provado com equivalente open source local | Sem prova |
|---|---|---|---|---|---|---|---|
| aws | 0 | 4 | 13 | 4 | 0 | 8 | 29 |
| azure | 0 | 2 | 0 | 0 | 0 | 13 | 43 |
| gcp | 0 | 2 | 2 | 0 | 0 | 13 | 41 |
| oci | 1 | 0 | 2 | 0 | 0 | 13 | 42 |

## Segurança

| Verificação | Resultado |
|---|---|
| Arquivos rastreados / de texto varridos | 423 / 396 |
| Valores de segredo em arquivos rastreados | 0 |
| Commits com padrão de segredo (todas as refs, 124 commits) | 0 |
| E-mails fora da lista permitida | 0 |
| Arquivos sensíveis rastreados (.env, .pem, .key, credenciais) | 0 |
| Caminhos que precisam ficar ignorados | `_private/cloud360/x.json` ok, `_private/cloud360/cloud_accounts.json` ok, `_private/cloud360/oracle.json` ok, `.env` ok, `deploy/oracle/.env` ok, `secrets/x.pem` ok, `handoff/inbox/x.json` ok, `00_INBOX_REFERENCIAS/x.json` ok |

### Contêineres e imagens

| Arquivo | Imagens / FROM | Fixadas | Portas em loopback | Endurecimento |
|---|---|---|---|---|
| `cloud360/compose/storage.yml` | 4 | 4 | 0/0 | — |
| `cloud360/labs/compose.yml` | 20 | 20 | 0/0 | read_only: true 3, cap_drop 3, no-new-privileges 3, user 2, mem_limit 20, 127.0.0.1 20 |
| `cloud360/serverless/Dockerfile.cloudrun` | 1 FROM | 0 por digest | — | usuário não root: sim |
| `deploy/oracle/Dockerfile` | 1 FROM | 1 por digest | — | usuário não root: sim |
| `deploy/oracle/compose.yaml` | 1 | 1 | 1/1 | read_only: true 1, cap_drop 1, no-new-privileges 1, user 1, mem_limit 1, 127.0.0.1 4 |
| `platform/floci/docker-compose.yml` | 1 | 1 | 0/0 | — |
| `platform/images/argus-api/Dockerfile` | 1 FROM | 0 por digest | — | usuário não root: sim |
| `platform/images/churn-api/Dockerfile` | 1 FROM | 0 por digest | — | usuário não root: sim |
| `platform/images/creditscore-app/Dockerfile` | 1 FROM | 0 por digest | — | usuário não root: sim |
| `platform/images/omnimind-api/Dockerfile` | 1 FROM | 0 por digest | — | usuário não root: sim |
| `platform/images/riskcredit-train/Dockerfile` | 1 FROM | 0 por digest | — | usuário não root: sim |
| `platform/images/themis-api/Dockerfile` | 1 FROM | 0 por digest | — | usuário não root: sim |

### VPS Oracle (última verificação externa)

Execução `cloud360-oracle-verify-4cb4cea2e588` · PASS · 2026-12-08T05:31:13+00:00.

| Verificação | Resultado |
|---|---|
| `public_https_page_200` | PASS |
| `security_headers` | PASS |
| `oracle_is_the_only_active_real` | PASS |
| `other_clouds_off_after_validation` | PASS |
| `emulators_not_shown_as_real` | PASS |
| `deployment_is_showcase` | PASS |
| `legend_has_six_classes` | PASS |
| `visitor_post_refused` | PASS |
| `visitor_delete_refused` | PASS |
| `unknown_account_400` | PASS |
| `route_200 /api/v1/overview` | PASS |
| `route_200 /api/v1/catalog/services?q=lambda` | PASS |
| `route_200 /api/v1/platform/topology` | PASS |
| `route_200 /api/v1/inventory?provider=aws` | PASS |
| `admin_ports_closed_on_public_ip` | PASS |
| `public_ip_has_no_showcase_8780` | PASS |
| `container_healthy` | PASS |
| `container_hardened` | PASS |
| `published_only_on_loopback` | PASS |
| `no_provisioning_code_in_image` | PASS |
| `prometheus_target_up` | PASS |
| `alert_rules_loaded` | PASS |
| `logs_in_existing_loki` | PASS |
| `grafana_dashboard_provisioned` | PASS |
| `existing_containers_still_running` | PASS |
| `funnel_on_8443` | PASS |
