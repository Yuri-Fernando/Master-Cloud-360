# Auditoria de capacidades e segurança · Cloud 360

Gerado por [`tools/capability_audit.py`](../../tools/capability_audit.py) · execução `cloud360-capability-audit-da83a98b4c92` · commit `274aa69` com mudanças não commitadas · veredito **PASS_WITH_FINDINGS**.

Este relatório diz, para cada módulo, se ele é real, emulado ou sintético, e se a prova dele foi reexecutada. Ele não inventa nada: cada linha sai do registro de módulos, do índice de evidências, dos arquivos de evidência conferidos pelo SHA-256 e da última reexecução local.

## Resumo

| Item | Valor |
|---|---|
| Módulos | 49 |
| Classificação | Simulado 19 · Sob demanda 14 · Emulado 8 · Evidência histórica de execução real 5 · Nuvem real desligada após validação 2 · Infraestrutura real ativa 1 |
| Natureza dos dados | not_applicable 21 · real 6 · synthetic 22 |
| Integração | 0 quebradas, 0 lacunas abertas, 25 justificadas, 0 órfãos |
| Artefatos de evidência | OK 352 |
| Reexecução local | 28/30 PASS; FAIL: aws_deploy_floci, observability_proof |
| Segredos em arquivos rastreados e no histórico | 0 |
| Arquivos sensíveis rastreados | 0 |

## Achados e limites conhecidos

- **RAG.** `cloud360-pr24-rag-6abb39cc6be6` RESOLVED em `omnimind_never_answers_from_wrong_source`. O corpus cresceu: o commit 0240ed3 (FINOPS.md) entrou 18 min depois do último PASS e trouxe a frase 'Um Lambda real teria cold start, e o runtime Python...'. O backend de comparação só vetorial (OmniMind fixado) deixa SERVERLESS_LAB_A.md fora do top-3 e responde a pergunta lambda_runtime com FINOPS.md. O caminho governado (híbrido BM25 + OmniMind) seguiu com hit@3 1,0 e acurácia 1,0 no mesmo run. A checagem não foi afrouxada. O backend só vetorial fica como comparação com regressão conhecida; o agente usa o híbrido.
- **Floci.** `aws.container-registry` sem suporte no emulador: O ECR do Floci usa um registro de apoio iniciado pelo socket do Docker; o floci-aws do laboratório não tem socket (por política). Criar e descrever funcionaram.
- **Floci.** `aws.managed-container-jobs` sem suporte no emulador: RunTask accepted but no container ran (needs the Docker socket): Failed to start: the containers a previous run of Floci left on the Docker daemon could not be removed yet
- **Floci.** `aws.query-on-object-storage` sem suporte no emulador: query FAILED: java.net.SocketException: No such file or directory
- **Floci.** `aws.warehouse` sem suporte no emulador: An error occurred (InternalFailure) when calling the CreateCluster operation (reached max retries: 0): Failed to start container: Failed to remove stale container floci-aws-redshift-000000000000-c360-
- **VPS Oracle.** Coolify publica 8000/6001/6002 em 0.0.0.0; o Docker contorna o UFW e só a Security List da OCI bloqueia. Reportado, não alterado.
- **Catálogo.** Estado CANONICAL: 161 de 232 serviços com prova (execução PASS no índice e SHA-256 conferido); o resto fica NOT_VERIFIED.
- **Integração.** Lacunas justificadas por desenho: api 13, evidence 1, mcp_ready 5, observability 6 (motivo de cada uma em docs/audit/INTEGRATION_AUDIT.md).
- **Falhou e foi corrigido.** `cloud360-aiops-vps-drill-f92f9fb5db5c`: EWMA e MAD marcaram o disco plano em 26 % como anômalo e o RCA culpou o host durante a queda da vitrine. Correção: sinais de saturação só contam com valor >= 50 % do limite (EFFECT_FLOOR). O replay da mesma janela e o segundo simulado passaram.
- **Falhou e foi corrigido.** `cloud360-oracle-verify-f88e07a4b8b5`: logs_in_existing_loki = 0: consulta feita antes da primeira ingestão do Alloy; a verificação seguinte achou 105 linhas
- **Falhou e foi corrigido.** `cloud360-floci-sweep-faf9239b23e6`: ECR e Resource Groups marcados FAILED; eram limites do emulador. Classificação corrigida pela mensagem do emulador e pela falta do socket.
- **Falhou e foi corrigido.** `cloud360-floci-sweep-82dbab0209bd`: Erro operacional: rodou junto com o lb_proof no mesmo projeto Compose e a rede conflitou. Provas do laboratório rodam uma de cada vez.
- **Falhou e foi corrigido.** `cloud360-floci-sweep-4c212c040940`: Esperar 40 s pelo registro do ECR não resolve: ele nunca sobe sem o socket.
- **Falhou e foi corrigido.** `cloud360-floci-sweep-b703a7608a03`: PASS, mas o Security Hub saiu UNSUPPORTED por falta do BatchImportFindings; o ciclo passou a provar o plano de controle (habilitar e descrever).
- **Falhou e foi corrigido.** `cloud360-floci-sweep-4b2df1dbfb10`: FAIL por erro meu: o achado de teste do Security Hub ficou incompleto e o botocore recusou antes de chamar o emulador.
- **Falhou e foi corrigido.** `cloud360-floci-sweep-c8be82e8f2ac`: PASS, mas o Security Hub saiu UNSUPPORTED porque o DisableSecurityHub não é emulado; a desativação passou a ser registrada como lacuna.
- **Falhou e foi corrigido.** `dev (sem artefato)`: Falso positivo meu, pego antes de registrar: o ciclo do ECS RunTask aceitou STOPPED como sucesso, mas a tarefa nunca subiu (TaskFailedToStart, precisa do Docker). O critério passou a exigir contêiner com saída 0.
- **Falhou e foi corrigido.** `cloud360-floci-sweep-a0c0d318cb25`: PASS; substituída porque Resource Groups por tag seguia sem suporte. O ciclo passou a provar a metade Organizations da entrada "Resource Groups/Organizations" (organização e OU), mantendo registrado que grupos por tag não são emulados.

Os dados de clientes, eventos de AIOps, caos e carga são sintéticos. As nuvens AWS, Google Cloud e Azure subiram de verdade em 08/12/2026 e foram destruídas com verificação de zero; só a VPS Oracle fica no ar. Nada aqui é métrica de produção.

## Módulos

| Módulo | Classificação | Dados | Ambientes | Estado | Evidência (artefatos) | Reexecução |
|---|---|---|---|---|---|---|
| `catalog` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr04: OK 4; catalog_v2: PASS | — |
| `inventory` | Emulado | not_applicable | local, Floci AWS, Floci Azure, Floci GCP, Floci OCI | EMULATOR_API | pr04: OK 4; pr20: OK 2 | — |
| `sandbox` | Emulado | not_applicable | local, Floci AWS, Floci Azure, Floci GCP, Floci OCI | EMULATOR_API | pr02: OK 8; pr03: OK 3; pr20: OK 2 | — |
| `provider_storage` | Emulado | not_applicable | local, Floci AWS, Floci Azure, Floci GCP, Floci OCI | EMULATOR_API | pr02: OK 8; pr20: OK 2 | — |
| `provider_pubsub` | Emulado | not_applicable | local, Floci GCP | EMULATOR_API | pr03: OK 3 | — |
| `provider_queue_oci` | Emulado | not_applicable | local, Floci OCI | EMULATOR_API | pr20: OK 2 | — |
| `provider_aws_data` | Emulado | not_applicable | local, Floci AWS | EMULATOR_API | pr31: OK 3; floci_sweep_2026_12_08: OK 6 | aws_data_proof PASS |
| `provider_multicloud_sweep` | Emulado | not_applicable | local, Floci Azure, Floci GCP, Floci OCI | EMULATOR_API | floci_multicloud_2026_12_08: OK 2 | — |
| `customer_activity` | Simulado | synthetic | local | LOCALLY_TESTED | pr06: DATA_PLANE_VERIFIED_LOCAL; pr07: OK 2; pr08: PASS; pr16: OK 2 | — |
| `customer360` | Simulado | synthetic | local | LOCALLY_TESTED | pr12: PASS; pr16: OK 2 | — |
| `activity_stream` | Simulado | synthetic | local | LOCALLY_TESTED | pr18: OK 1 | activity_stream_proof PASS |
| `incremental_sql` | Simulado | synthetic | local | LOCALLY_TESTED | pr13: PASS | — |
| `postgres_dbre` | Simulado | synthetic | local | LOCALLY_TESTED | pr14: PASS; pr17: OK 2 | flyway_proof PASS, postgres_proof PASS |
| `iac_postgres` | Emulado | not_applicable | local, Floci AWS | EMULATOR_API | pr17: OK 2 | iac_proof PASS |
| `model_manifest` | Simulado | synthetic | local | LOCALLY_TESTED | pr09: PASS | — |
| `mlops_registry` | Simulado | synthetic | local | LOCALLY_TESTED | pr21: OK 3 | mlops_proof PASS |
| `governance_gate` | Simulado | synthetic | local | LOCALLY_TESTED | pr10: PASS | themis_proof PASS |
| `image_scan` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr32: OK 3; supply_chain_2026_12_08: OK 2 | supply_chain PASS |
| `mcp_readonly` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr11: PASS | mcp_readonly_proof PASS |
| `dashboard` | Evidência histórica de execução real | real | local, evidência histórica | LOCALLY_TESTED | pr05: PASS; pr08: PASS; pr16: OK 2 | dashboard_ui_proof PASS |
| `telemetry` | Evidência histórica de execução real | real | local, evidência histórica | LOCALLY_TESTED | pr15: OK 19 | — |
| `tracing` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr16: OK 2 | — |
| `workload` | Simulado | synthetic | local | LOCALLY_TESTED | pr15: OK 19; pr16: OK 2 | — |
| `serverless_lab` | Nuvem real desligada após validação | synthetic | local, Floci AWS, nuvem real desligada, evidência histórica | LOCAL_RUNTIME | pr19: OK 1 | serverless_proof PASS |
| `load_balancer_lab` | Simulado | synthetic | local | LOCAL_RUNTIME | pr22: OK 8 | lb_proof PASS |
| `k8s_lab` | Simulado | synthetic | local | LOCAL_RUNTIME | pr29: OK 7 | k8s_proof PASS |
| `ci_pipeline` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr30: OK 5 | — |
| `multi_tenant_lab` | Simulado | synthetic | local | LOCAL_RUNTIME | pr23: OK 5 | tenant_proof PASS |
| `governed_rag` | Simulado | synthetic | local | LOCALLY_TESTED | pr24: OK 17; rag_study_2026_12_08: OK 2 | rag_proof PASS, rag_retrieval_study PASS |
| `chaos_lab` | Simulado | synthetic | local | LOCALLY_TESTED | pr25: OK 4 | chaos_proof PASS |
| `finops_lab` | Simulado | synthetic | local | LOCALLY_TESTED | pr26: OK 4 | finops_proof PASS |
| `bi_lab` | Simulado | synthetic | local | LOCALLY_TESTED | pr27: OK 4 | bi_proof PASS |
| `market_matrix` | Sob demanda | real | local | LOCALLY_TESTED | pr28: OK 11 | market_matrix_build PASS, market_matrix PASS |
| `loadgen` | Simulado | synthetic | local | LOCALLY_TESTED | pr15: OK 19 | capacity_proof PASS |
| `observability_stack` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 19; pr16: OK 2 | observability_proof FAIL |
| `aiops` | Evidência histórica de execução real | synthetic | local, evidência histórica | LOCALLY_TESTED | pr15: OK 19; aiops_vps_2026_12_08: OK 6; aiops_study_2026_12_08: OK 3 | aiops_evaluation PASS, aiops_study PASS |
| `aiops_drift` | Simulado | synthetic | local | LOCALLY_TESTED | pr34: OK 2 | drift_proof PASS |
| `lab_runtime` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 19 | — |
| `storage_manager` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 19 | — |
| `platform_registry` | Sob demanda | not_applicable | local | LOCALLY_TESTED | pr15: OK 19 | — |
| `context_ingest` | Sob demanda | not_applicable | local | LOCALLY_TESTED | session: SESSION_MARKER | — |
| `jarvis_workspace` | Sob demanda | not_applicable | local | LOCALLY_TESTED | jarvis: PENDING_PRIVATE_JARVIS_INTEGRATION | — |
| `ecosystem_repos` | Sob demanda | not_applicable | local | LOCALLY_TESTED | repo_pins_2026_12_08: OK 1 | — |
| `mcp_real_profiles` | Sob demanda | not_applicable | local, nuvem real desligada | REAL_CONNECTION_PENDING | pr11: PASS | — |
| `aws_real_records` | Evidência histórica de execução real | real | evidência histórica | AWS_REAL_HISTORICAL | — | — |
| `live_clouds` | Nuvem real desligada após validação | real | local, Floci AWS, nuvem real desligada, evidência histórica | E2E_VALIDATED | clouds_live_2026_12_08: OK 17 | aws_deploy_floci FAIL, gcp_deploy_local PASS, azure_deploy_local PASS |
| `oracle_showcase` | Infraestrutura real ativa | real | nuvem real ativa | E2E_VALIDATED | oracle_showcase_2026_12_08: OK 17; oracle_showcase_2026_12_09: OK 1; oracle_restore_2026_12_08: OK 2 | oracle_restore PASS |
| `credit_risk_lab` | Simulado | synthetic | local | LOCALLY_TESTED | credit_risk_2026_12_08: OK 3; notebooks_credit_risk_2026_12_08: OK 1 | — |
| `de_lab` | Evidência histórica de execução real | synthetic | local, evidência histórica | LOCALLY_TESTED | de_lab_proof_2026_12_09: OK 2; azure_real_2026_12_09: OK 1 | — |

`ABSENT` quer dizer que o arquivo de evidência fica em `_private/` (fora do git) e não está nesta máquina. `OK` quer dizer que o arquivo existe e o SHA-256 confere com o índice.

## Reexecução local de todas as provas

| Prova | Resultado | Duração (s) | Início (UTC) |
|---|---|---|---|
| `activity_stream_proof` | PASS | 762 | 2026-12-08T19:29:42+00:00 |
| `aiops_evaluation` | PASS | 52 | 2026-12-08T20:15:47+00:00 |
| `aiops_study` | PASS | 192 | 2026-12-08T20:16:39+00:00 |
| `aws_data_proof` | PASS | 37 | 2026-12-08T19:43:30+00:00 |
| `aws_deploy_floci` | FAIL | 202 | 2026-12-08T20:22:36+00:00 |
| `azure_deploy_local` | PASS | 19 | 2026-12-08T20:27:06+00:00 |
| `bi_proof` | PASS | 312 | 2026-12-08T20:05:39+00:00 |
| `capacity_proof` | PASS | 105 | 2026-12-08T19:51:44+00:00 |
| `chaos_proof` | PASS | 182 | 2026-12-08T20:01:00+00:00 |
| `dashboard_ui_proof` | PASS | 22 | 2026-12-08T20:27:25+00:00 |
| `drift_proof` | PASS | 64 | 2026-12-08T20:14:43+00:00 |
| `finops_proof` | PASS | 97 | 2026-12-08T20:04:02+00:00 |
| `flyway_proof` | PASS | 128 | 2026-12-08T19:21:23+00:00 |
| `gcp_deploy_local` | PASS | 68 | 2026-12-08T20:25:58+00:00 |
| `iac_proof` | PASS | 371 | 2026-12-08T19:23:31+00:00 |
| `k8s_proof` | PASS | 228 | 2026-12-08T20:10:55+00:00 |
| `lb_proof` | PASS | 154 | 2026-12-08T19:53:30+00:00 |
| `market_matrix` | PASS | 3 | 2026-12-08T20:10:52+00:00 |
| `market_matrix_build` | PASS | 1 | 2026-12-08T20:10:51+00:00 |
| `mcp_readonly_proof` | PASS | 10 | 2026-12-08T19:20:40+00:00 |
| `mlops_proof` | PASS | 5 | 2026-12-08T19:44:06+00:00 |
| `observability_proof` | FAIL | 452 | 2026-12-08T19:44:12+00:00 |
| `oracle_restore` | PASS | 66 | 2026-12-08T20:27:47+00:00 |
| `postgres_proof` | PASS | 33 | 2026-12-08T19:20:50+00:00 |
| `rag_proof` | PASS | 122 | 2026-12-08T19:58:58+00:00 |
| `rag_retrieval_study` | PASS | 164 | 2026-12-08T20:19:51+00:00 |
| `serverless_proof` | PASS | 65 | 2026-12-08T19:42:24+00:00 |
| `supply_chain` | PASS | 390 | 2026-12-08T20:28:53+00:00 |
| `tenant_proof` | PASS | 174 | 2026-12-08T19:56:04+00:00 |
| `themis_proof` | PASS | 8 | 2026-12-08T19:20:32+00:00 |

## Catálogo de serviços: nível de prova

Fonte: CANONICAL · 232 serviços.

| Nível | Serviços |
|---|---|
| Real ativo agora | 1 |
| Real validado e desligado | 8 |
| Plano de dados provado no emulador | 43 |
| Plano de controle provado no emulador | 56 |
| Mesmo artefato provado em contêiner local | 0 |
| Padrão provado com equivalente open source local | 53 |
| Sem prova | 71 |

| Provedor | Real ativo agora | Real validado e desligado | Plano de dados provado no emulador | Plano de controle provado no emulador | Mesmo artefato provado em contêiner local | Padrão provado com equivalente open source local | Sem prova |
|---|---|---|---|---|---|---|---|
| aws | 0 | 4 | 13 | 25 | 0 | 9 | 7 |
| azure | 0 | 2 | 9 | 12 | 0 | 15 | 20 |
| gcp | 0 | 2 | 10 | 9 | 0 | 15 | 22 |
| oci | 1 | 0 | 11 | 10 | 0 | 14 | 22 |

## Segurança

| Verificação | Resultado |
|---|---|
| Arquivos rastreados / de texto varridos | 563 / 513 |
| Valores de segredo em arquivos rastreados | 0 |
| Commits com padrão de segredo (todas as refs, 151 commits) | 0 |
| E-mails fora da lista permitida | 4 |
| Arquivos sensíveis rastreados (.env, .pem, .key, credenciais) | 0 |
| Caminhos que precisam ficar ignorados | `_private/cloud360/x.json` ok, `_private/cloud360/cloud_accounts.json` ok, `_private/cloud360/oracle.json` ok, `.env` ok, `deploy/oracle/.env` ok, `secrets/x.pem` ok, `handoff/inbox/x.json` ok, `00_INBOX_REFERENCIAS/x.json` ok |

Achados (arquivo e linha, nunca o valor):

- `cloud360/data_engineering/bundle/resources/credit_lakehouse_job.yml:17` e-mail @example.test
- `cloud360/data_engineering/nosql.py:48` e-mail @lake.dfs.core.windows.net
- `cloud360/tests/test_real_records.py:11` e-mail @exemplo.com.br
- `cloud360/tests/test_real_records.py:19` e-mail @exemplo.com.br

Abrangência e limites da varredura de segredos:

- Detecção por formato conhecido (regex): chaves AWS AKIA/ASIA, chave privada PEM, tokens GitHub, chave Google AIza, sk-, Supabase sbp_, segredo OAuth do Google (prefixo GOCSPX), segredo de webhook do Stripe (prefixo whsec), Slack xox* e JWT. Senha arbitrária, connection string sem prefixo e segredo de alta entropia sem formato não são detectados.
- Arquivos atuais: só extensões de texto conhecidas, até 2 MB e em UTF-8; binários, imagens, PDFs e arquivos em outra codificação ficam fora. Linhas que definem a própria regex são puladas.
- Histórico: commits alcançáveis por qualquer ref (`git log --all -G`). Stash, reflog, objetos órfãos e forks remotos ficam fora. Excluídos: cloud360/showcase.py e tools/capability_audit.py, que definem os próprios padrões (desde 08/12/2026 o histórico também cobre Slack, JWT e cloud360/tests/).
- Submódulos: só o ponteiro é varrido, não o conteúdo do repositório apontado.
- Não rastreados e ignorados (_private/, .env, inbox) não são varridos de propósito; a cobertura do .gitignore é conferida à parte.
- Zero achados não prova ausência de segredo; prova só que nenhum destes formatos aparece no escopo acima.

Revisão de SBOM, licenças e endurecimento por serviço: [SUPPLY_CHAIN](SUPPLY_CHAIN.md).

### Contêineres e imagens

| Arquivo | Imagens / FROM | Fixadas | Portas em loopback | Endurecimento |
|---|---|---|---|---|
| `cloud360/compose/storage.yml` | 4 | 4 | 0/0 | — |
| `cloud360/credit_risk/Dockerfile.offline` | 1 FROM | 0 por digest | — | usuário não root: não |
| `cloud360/data_engineering/Dockerfile` | 1 FROM | 0 por digest | — | usuário não root: não |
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

Execução `cloud360-oracle-verify-3b66c95d9f03` · PASS · 2026-12-08T07:15:35+00:00.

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
