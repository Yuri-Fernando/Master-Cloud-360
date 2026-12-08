# Auditoria global de integração · Cloud 360

Gerado por `tools/integration_audit.py` a partir de `cloud360/platform_modules.json`, das rotas do dashboard, das ferramentas MCP-ready, do índice de evidências e das suítes de teste.

**Veredito** `INTEGRATED_WITH_GAPS` · módulos 46 · ligações quebradas 0 · lacunas 26 · código sem registro 0

| Módulo | Camada | Estado | Código | Testes | API | MCP | Evidência | Catálogo | Observabilidade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `catalog` | capability_catalog | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `inventory` | resource_inventory | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `sandbox` | sandbox_manager | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_storage` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_pubsub` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_queue_oci` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `provider_aws_data` | provider_adapters | EMULATOR_API | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `customer_activity` | data_integration | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `customer360` | data_integration | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `activity_stream` | data_integration | LOCALLY_TESTED | PASS | PASS | GAP | PASS | PASS | PASS | PASS |
| `incremental_sql` | data_integration | LOCALLY_TESTED | PASS | PASS | GAP | PASS | PASS | PASS | GAP |
| `postgres_dbre` | data_integration | LOCALLY_TESTED | PASS | PASS | GAP | PASS | PASS | PASS | GAP |
| `iac_postgres` | infrastructure_as_code | EMULATOR_API | PASS | PASS | GAP | PASS | PASS | PASS | N/A |
| `model_manifest` | model_management | LOCALLY_TESTED | PASS | PASS | GAP | PASS | PASS | PASS | N/A |
| `mlops_registry` | model_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `governance_gate` | security_policy | LOCALLY_TESTED | PASS | PASS | GAP | PASS | PASS | PASS | N/A |
| `image_scan` | security_policy | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `mcp_readonly` | mcp_gateway_future | LOCALLY_TESTED | PASS | PASS | GAP | PASS | PASS | PASS | N/A |
| `dashboard` | dashboard | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `telemetry` | observability | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `tracing` | observability | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `workload` | workload_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `serverless_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | GAP | PASS | PASS | PASS | GAP |
| `load_balancer_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `k8s_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `ci_pipeline` | infrastructure_as_code | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `multi_tenant_lab` | workload_management | LOCAL_RUNTIME | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `governed_rag` | model_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `chaos_lab` | sandbox_manager | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `finops_lab` | finops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `bi_lab` | dashboard | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | GAP |
| `market_matrix` | capability_catalog | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `loadgen` | workload_management | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `observability_stack` | observability | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `aiops` | aiops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `aiops_drift` | aiops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | GAP |
| `lab_runtime` | sandbox_manager | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `storage_manager` | finops | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `platform_registry` | jarvis_integration | LOCALLY_TESTED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `context_ingest` | jarvis_integration | LOCALLY_TESTED | PASS | PASS | GAP | GAP | PASS | PASS | N/A |
| `jarvis_workspace` | jarvis_integration | LOCALLY_TESTED | PASS | PASS | GAP | GAP | PASS | PASS | N/A |
| `ecosystem_repos` | jarvis_integration | DOCUMENTED | PASS | PASS | GAP | GAP | GAP | PASS | N/A |
| `mcp_real_profiles` | mcp_gateway_future | REAL_CONNECTION_PENDING | PASS | PASS | GAP | GAP | PASS | PASS | N/A |
| `aws_real_records` | resource_inventory | AWS_REAL_HISTORICAL | PASS | GAP | GAP | GAP | GAP | PASS | N/A |
| `live_clouds` | provider_adapters | E2E_VALIDATED | PASS | PASS | PASS | PASS | PASS | PASS | N/A |
| `oracle_showcase` | dashboard | E2E_VALIDATED | PASS | PASS | PASS | PASS | PASS | PASS | PASS |

## Código fora do registro (órfão ou utilitário de CLI)

- nenhum

## Rotas da API sem teste que as cite

- nenhum

## Ferramentas MCP-ready sem teste que as cite

- nenhum

## Ferramentas MCP-ready sem módulo dono

- nenhum

## Constantes duplicadas entre módulos

- nenhuma

## Pins conflitantes em requirements

- nenhum

## Lacunas por módulo

- `activity_stream`: api
- `incremental_sql`: api
- `incremental_sql`: observability
- `postgres_dbre`: api
- `postgres_dbre`: observability
- `iac_postgres`: api
- `model_manifest`: api
- `governance_gate`: api
- `mcp_readonly`: api
- `serverless_lab`: api
- `serverless_lab`: observability
- `bi_lab`: observability
- `aiops_drift`: observability
- `context_ingest`: api
- `context_ingest`: mcp_ready
- `jarvis_workspace`: api
- `jarvis_workspace`: mcp_ready
- `ecosystem_repos`: api
- `ecosystem_repos`: mcp_ready
- `ecosystem_repos`: evidence
- `mcp_real_profiles`: api
- `mcp_real_profiles`: mcp_ready
- `aws_real_records`: tests
- `aws_real_records`: api
- `aws_real_records`: mcp_ready
- `aws_real_records`: evidence
