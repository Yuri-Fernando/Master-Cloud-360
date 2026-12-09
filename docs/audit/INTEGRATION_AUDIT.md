# Auditoria global de integração · Cloud 360

Gerado por `tools/integration_audit.py` a partir de `cloud360/platform_modules.json`, das rotas do dashboard, das ferramentas MCP-ready, do índice de evidências e das suítes de teste.

**Veredito** `INTEGRATED_WITH_JUSTIFIED_GAPS` · módulos 49 · ligações quebradas 0 · lacunas abertas 0 · lacunas justificadas 25 · código sem registro 0

| Módulo | Camada | Estado | Código | Testes | API | MCP | Evidência | Catálogo | Observabilidade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `catalog` | capability_catalog | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `inventory` | resource_inventory | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `sandbox` | sandbox_manager | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_storage` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_pubsub` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_queue_oci` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_aws_data` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_multicloud_sweep` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `customer_activity` | data_integration | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `customer360` | data_integration | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `activity_stream` | data_integration | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | PASS |
| `incremental_sql` | data_integration | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | JUSTIFIED |
| `postgres_dbre` | data_integration | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | JUSTIFIED |
| `iac_postgres` | infrastructure_as_code | EMULATOR_API | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | N/A |
| `model_manifest` | model_management | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | N/A |
| `mlops_registry` | model_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `governance_gate` | security_policy | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | N/A |
| `image_scan` | security_policy | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `mcp_readonly` | mcp_gateway_future | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | N/A |
| `dashboard` | dashboard | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `telemetry` | observability | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `tracing` | observability | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `workload` | workload_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `serverless_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | JUSTIFIED | PASS | PASS | PASS | JUSTIFIED |
| `load_balancer_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `k8s_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `ci_pipeline` | infrastructure_as_code | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `multi_tenant_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `governed_rag` | model_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `chaos_lab` | sandbox_manager | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `finops_lab` | finops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `bi_lab` | dashboard | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | JUSTIFIED |
| `market_matrix` | capability_catalog | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `loadgen` | workload_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `observability_stack` | observability | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `aiops` | aiops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `aiops_drift` | aiops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | JUSTIFIED |
| `lab_runtime` | sandbox_manager | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `storage_manager` | finops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `platform_registry` | jarvis_integration | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `context_ingest` | jarvis_integration | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | JUSTIFIED | PASS | PASS | N/A |
| `jarvis_workspace` | jarvis_integration | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | JUSTIFIED | PASS | PASS | N/A |
| `ecosystem_repos` | jarvis_integration | LOCALLY_TESTED | PASS | PASS | JUSTIFIED | JUSTIFIED | PASS | PASS | N/A |
| `mcp_real_profiles` | mcp_gateway_future | REAL_CONNECTION_PENDING | PASS | PASS | JUSTIFIED | JUSTIFIED | PASS | PASS | N/A |
| `aws_real_records` | resource_inventory | AWS_REAL_HISTORICAL | PASS | PASS | JUSTIFIED | JUSTIFIED | JUSTIFIED | PASS | N/A |
| `live_clouds` | provider_adapters | E2E_VALIDATED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `oracle_showcase` | dashboard | E2E_VALIDATED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `credit_risk_lab` | model_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `de_lab` | data_integration | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | JUSTIFIED |

## Código fora do registro (órfão ou utilitário de CLI)

- nenhum

## Rotas da API sem teste que as cite

- nenhum

## Ferramentas MCP-ready sem teste que as cite

- nenhum

## Ferramentas MCP-ready sem módulo dono

- nenhum

## Constantes duplicadas entre módulos

- `PROVIDERS` em `cloud360/catalog.py`, `cloud360/azure_real/azure_lab.py`, `tools/azure_readonly_inspect.py`

## Pins conflitantes em requirements

- nenhum

## Lacunas abertas por módulo

- nenhuma

## Lacunas justificadas por desenho (não contam como PASS)

- `activity_stream` · api: Prova em lote sem serviço de longa duração: o resultado é o artefato verificado por SHA-256, lido pela ferramenta MCP cloud360_evidence; /api/v1/platform/modules lista a chave da prova. Uma rota própria só repetiria o mesmo JSON.
- `incremental_sql` · api: Prova em lote sem serviço de longa duração: o resultado é o artefato verificado por SHA-256, lido pela ferramenta MCP cloud360_evidence; /api/v1/platform/modules lista a chave da prova. Uma rota própria só repetiria o mesmo JSON.
- `incremental_sql` · observability: Execução em lote de segundos a minutos, sem processo para o Prometheus raspar; as medidas (contagens, tempos, reconciliação) ficam no artefato da prova. Uma métrica de processo morto seria sempre vazia.
- `postgres_dbre` · api: Prova em lote sem serviço de longa duração: o resultado é o artefato verificado por SHA-256, lido pela ferramenta MCP cloud360_evidence; /api/v1/platform/modules lista a chave da prova. Uma rota própria só repetiria o mesmo JSON.
- `postgres_dbre` · observability: Execução em lote de segundos a minutos, sem processo para o Prometheus raspar; as medidas (contagens, tempos, reconciliação) ficam no artefato da prova. Uma métrica de processo morto seria sempre vazia. O PostgreSQL do laboratório sobe e desce dentro da prova.
- `iac_postgres` · api: Módulo Terraform aplicado contra o emulador dentro da prova (plan/apply/destroy); não há estado vivo a consultar depois. O resultado é lido pela ferramenta MCP cloud360_evidence.
- `model_manifest` · api: Prova em lote sem serviço de longa duração: o resultado é o artefato verificado por SHA-256, lido pela ferramenta MCP cloud360_evidence; /api/v1/platform/modules lista a chave da prova. Uma rota própria só repetiria o mesmo JSON.
- `governance_gate` · api: Adaptador de contrato chamado dentro de outros fluxos (RAG, remediação); uma rota que aceitasse política arbitrária abriria superfície de decisão sem auditoria. As decisões registradas saem pela ferramenta MCP cloud360_evidence.
- `mcp_readonly` · api: É o próprio servidor MCP: a interface dele são as seis ferramentas registradas, que leem as mesmas funções das rotas do dashboard. Uma rota HTTP para o MCP duplicaria a superfície.
- `serverless_lab` · api: Prova em lote sem serviço de longa duração: o resultado é o artefato verificado por SHA-256, lido pela ferramenta MCP cloud360_evidence; /api/v1/platform/modules lista a chave da prova. Uma rota própria só repetiria o mesmo JSON. O runtime Lambda emulado existe só durante a prova.
- `serverless_lab` · observability: Execução em lote de segundos a minutos, sem processo para o Prometheus raspar; as medidas (contagens, tempos, reconciliação) ficam no artefato da prova. Uma métrica de processo morto seria sempre vazia. Duração e cold start medidos ficam no artefato.
- `bi_lab` · observability: Carga em lote para o schema bi do PostgreSQL; o Grafana do laboratório lê as tabelas direto. Não há processo do Cloud 360 rodando para expor métricas; volumes por tabela ficam no artefato pr27.
- `aiops_drift` · observability: Avaliação offline de detectores sobre séries sintéticas com rótulo; publicar métricas de uma avaliação offline confundiria com monitoramento real. Os números saem por /api/v1/aiops/drift a partir do artefato verificado.
- `context_ingest` · api: Ferramenta do operador que lê o workspace privado (_private/, pool Jarvis, handoffs não confiáveis). Expor por API ou MCP publicaria caminhos locais e material não revisado; fica só em CLI por segurança.
- `context_ingest` · mcp_ready: Ferramenta do operador que lê o workspace privado (_private/, pool Jarvis, handoffs não confiáveis). Expor por API ou MCP publicaria caminhos locais e material não revisado; fica só em CLI por segurança.
- `jarvis_workspace` · api: Ferramenta do operador que lê o workspace privado (_private/, pool Jarvis, handoffs não confiáveis). Expor por API ou MCP publicaria caminhos locais e material não revisado; fica só em CLI por segurança.
- `jarvis_workspace` · mcp_ready: Ferramenta do operador que lê o workspace privado (_private/, pool Jarvis, handoffs não confiáveis). Expor por API ou MCP publicaria caminhos locais e material não revisado; fica só em CLI por segurança.
- `ecosystem_repos` · api: Ferramenta do operador que lê o workspace privado (_private/, pool Jarvis, handoffs não confiáveis). Expor por API ou MCP publicaria caminhos locais e material não revisado; fica só em CLI por segurança. Os pins públicos estão em ecosystem/repos.json no repositório.
- `ecosystem_repos` · mcp_ready: Ferramenta do operador que lê o workspace privado (_private/, pool Jarvis, handoffs não confiáveis). Expor por API ou MCP publicaria caminhos locais e material não revisado; fica só em CLI por segurança.
- `mcp_real_profiles` · api: Ativa perfil MCP de conta real e sessão com MFA digitado pelo dono. Expor por API ou MCP permitiria abrir conexão real a partir do painel, o que a regra R$ 0 e a autorização por sessão proíbem.
- `mcp_real_profiles` · mcp_ready: Ativa perfil MCP de conta real e sessão com MFA digitado pelo dono. Expor por API ou MCP permitiria abrir conexão real a partir do painel, o que a regra R$ 0 e a autorização por sessão proíbem.
- `aws_real_records` · api: Registros da AWS real derivados de states Terraform locais; os brutos ficam fora do Git. O painel mostra só a classificação 'evidência histórica' do overview, nunca o registro, para não sugerir infraestrutura ativa.
- `aws_real_records` · mcp_ready: Mesmo motivo da API: dados reais históricos não passam por ferramenta de agente; o inventário mascarado está em docs/aws-real/INVENTARIO.md para leitura humana.
- `aws_real_records` · evidence: A sessão real (2026-11-12) é anterior ao índice de provas e não pode ser reexecutada: tocar a AWS real é proibido nesta etapa. O registro é o inventário mascarado em docs/aws-real/, não uma prova PASS.
- `de_lab` · observability: Lab em lote executado sob demanda em contêiner com --network none e numa sessão Azure real já destruída; não há processo contínuo para expor métricas. O resultado de cada etapa fica no índice de evidências e na rota /api/v1/de-lab.

## Justificativas obsoletas (a checagem não é mais lacuna)

- nenhuma
