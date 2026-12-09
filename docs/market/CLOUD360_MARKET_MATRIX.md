# Matriz de mercado e vagas · Cloud 360

Gerado por `tools/market_matrix.py`; não edite à mão. Fontes: matriz semente de 62 capacidades
(SHA-256 fixado em `cloud360/catalog.py`), amostra de 10 vagas coletada em 2026-11-23
(`cloud360/labs/market/job_sample_2026-11-23.json`), dicionário de termos
(`cloud360/labs/market/terms.json`) e registro de módulos (`cloud360/platform_modules.json`).

## Como ler

- **Demanda** é quantos dos 10 anúncios da amostra citam um termo da capacidade. É uma
  seleção, não um censo: o número não estima frequência de mercado.
- **Nível**: D0 catalogado; D1 o upstream (Floci) declara suporte, sem teste nosso; D3 há prova local com
  dados ou efeito, indexada e com teste. Documentação nunca vira D3.
- **Pontuação** (0–100) é a fórmula interna do adendo, não estatística: demand 0.35, reuse 0.25, floci 0.20, proof 0.10, cost 0.10.
- **Repositório planejado** vem da semente e não foi verificado; o repositório que implementa os níveis D3
  é este (AWS-Project), nos módulos listados.

## Método e limites da amostra

Seleção manual de anúncios públicos acessíveis em 23/11/2026, feita no adendo do projeto. Os requisitos abaixo são o texto do adendo, sem edição. A demanda por capacidade é a contagem de anúncios cujo texto casa com algum termo do dicionário cloud360/labs/market/terms.json; cada anúncio conta no máximo uma vez por capacidade.

Deduplicação: Um anúncio por empresa e cargo; nenhum par empresa e cargo se repete.

- Seleção, não censo: a amostra não estima frequência nacional nem internacional.
- Dez anúncios de sete famílias de cargo; a matriz lista as famílias do plano que a amostra não cobre.
- A localização vem da URL quando ela a traz. Só a vaga da Bunge traz data de publicação no adendo; as outras ficam sem data.
- O texto é o resumo de requisitos do adendo, não o anúncio integral; termos ausentes do resumo não contam como demanda.
- Os anúncios podem ter sido retirados depois da coleta; as URLs não foram revisitadas nesta etapa.
- O casamento por termos não separa requisito obrigatório de desejável.

Famílias de cargo na amostra: AI Engineer (2), Analytics Engineer (1), Data Architect (1), Data Engineer (3), DevOps Engineer (1), MLOps Engineer (1), Platform Engineer (1).

Famílias do plano fora da amostra: Cloud Engineer, Cloud Architect, SRE, Data Scientist, Machine Learning Engineer, LLMOps Engineer, AIOps Engineer, Backend Engineer, Software Engineer, FinOps Engineer, Database Reliability Engineer, Cloud Security Engineer.

## Resumo

- Capacidades da semente: 62; capacidades próprias da plataforma: 13.
- Níveis da semente: D0 10, D1 19, D3 33.
- Cobertura documental (D1 ou mais): 52/62; funcionalidade comprovada (D3): 33/62.
- Capacidades da semente citadas em ao menos um anúncio: 27; dessas, com prova local: 20.

## Próximas implementações sugeridas

Capacidades citadas na amostra e ainda sem prova local, pela pontuação:

| # | ID | Capacidade | Demanda | Nível | Pontuação |
| --- | --- | --- | --- | --- | --- |
| 1 | CLOUD-026 | Warehouse analítico | 5/10 | D1 | 71.7 |
| 2 | CLOUD-049 | Streaming analytics | 2/10 | D1 | 66.7 |
| 3 | CLOUD-021 | Workflows de orquestração | 1/10 | D1 | 60.8 |
| 4 | CLOUD-024 | Data Catalog | 3/10 | D1 | 60.5 |
| 5 | CLOUD-023 | Event streaming deliveries | 2/10 | D1 | 42.2 |
| 6 | CLOUD-051 | Feature Store | 1/10 | D0 | 36.8 |
| 7 | CLOUD-041 | GitOps multi-cluster | 1/10 | D0 | 24.3 |

## Matriz

| ID | Capacidade | Prioridade (semente) | Demanda | Empresas | Provedores (AWS · Azure · GCP · OCI) | Suporte Floci (documental) | Alternativa open source no lab | Repositório planejado | Teste | Evidência | Nível | Pontuação |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C360-001 | Load testing e capacity planning | — | 0/10 | — | — | — | k6 1.2, HAProxy 3.0 | AWS-Project | `test_loadbalancer.py`, `test_reaudit.py`, `test_workload_loadgen.py` | pr15, pr22 | D3 | 52.5 |
| C360-002 | Deteccao de anomalias (AIOps) | — | 0/10 | — | — | — | — | AWS-Project | `test_aiops.py`, `test_aiops_study.py`, `test_reaudit.py` | aiops_study_2026_12_08, aiops_vps_2026_12_08, pr15, pr34 | D3 | 52.5 |
| C360-003 | Previsao de capacidade e saturacao | — | 0/10 | — | — | — | — | AWS-Project | `test_aiops.py`, `test_aiops_study.py`, `test_reaudit.py` | aiops_study_2026_12_08, aiops_vps_2026_12_08, pr15 | D3 | 52.5 |
| C360-004 | Root cause analysis por grafo de dependencias | — | 0/10 | — | — | — | — | AWS-Project | `test_aiops.py`, `test_aiops_study.py`, `test_reaudit.py` | aiops_study_2026_12_08, aiops_vps_2026_12_08, pr15 | D3 | 52.5 |
| C360-005 | Self-healing governado (recommend-only, dry-run, aprovado) | — | 0/10 | — | — | — | — | AWS-Project | `test_aiops.py`, `test_aiops_study.py`, `test_reaudit.py` | aiops_study_2026_12_08, aiops_vps_2026_12_08, pr15 | D3 | 52.5 |
| C360-006 | Chaos engineering controlado | — | 0/10 | — | — | — | — | AWS-Project | `test_chaos.py`, `test_workload_loadgen.py` | pr15, pr16, pr25 | D3 | 52.5 |
| C360-007 | SLI, SLO, error budget e burn-rate | — | 1/10 | Bunge | — | — | Prometheus 2.55, Grafana 11.3 | AWS-Project | `test_platform.py`, `test_tracing.py` | pr15, pr16 | D3 | 58.3 |
| C360-008 | Gerenciamento de armazenamento e dependencias | — | 0/10 | — | — | — | — | AWS-Project | `test_platform.py`, `test_references.py`, `test_repo_pins.py`, `test_jarvis_workspace.py` | jarvis, pr15, repo_pins_2026_12_08 | D3 | 52.5 |
| C360-009 | Multi-tenancy (quotas, isolamento, medicao) | — | 0/10 | — | — | — | — | AWS-Project | `test_loadbalancer.py`, `test_workload_loadgen.py` | pr15, pr16, pr23 | D3 | 52.5 |
| C360-010 | Perfis de laboratorio independentes (Compose) | — | 2/10 | Accenture, Bunge | — | — | — | AWS-Project | `test_lab_lock.py`, `test_platform.py` | pr15 | D3 | 64.2 |
| C360-011 | Auditoria global de integracao | — | 0/10 | — | — | — | — | AWS-Project | `test_market_matrix.py`, `test_platform.py` | pr15, pr28 | D3 | 52.5 |
| C360-012 | Prontidao MCP (contratos, permissoes, gates) | — | 0/10 | — | — | — | — | AWS-Project | `test_mcp_readonly.py` | pr11 | D3 | 52.5 |
| C360-013 | Ingestao permanente de contexto (SHA-256, origem, status) | — | 0/10 | — | — | — | — | AWS-Project | `test_context_ingest.py` | session | D3 | 52.5 |
| CLOUD-001 | Object Storage | P0 | 4/10 | Egen, Itaú, SysMap, TTEC Digital | S3 · Blob Storage/ADLS Gen2 · Cloud Storage (GCS) · OCI Object Storage | AWS EXEC/API; AZ EXEC/API; GCP EXEC/API; OCI EXEC/API | Floci 2.4.0, floci-az 0.17.0, floci-gcp 0.13.0, floci-oci 0.8.0 | Argus, CreditScore | `test_catalog_inventory.py`, `test_consolidation.py`, `test_gcp_pubsub.py`, `test_storage.py` | floci_multicloud_2026_12_08, pr02, pr03, pr20 | D3 | 88.3 |
| CLOUD-002 | IAM, identidade, roles | P0 | 0/10 | — | IAM/STS · Entra ID/Managed Identity/RBAC · IAM/Service Account Credentials · OCI IAM/Compartments | AWS API; AZ API; GCP API; OCI API | — | AWS-Project, ThemisAI | — | — | D1 | 43.0 |
| CLOUD-003 | Gestão de segredos | P0 | 0/10 | — | Secrets Manager/SSM · Key Vault · Secret Manager · Vault/Secrets | Todos com APIs; versões e criptografia dependem do serviço | — | AWS-Project, ThemisAI | — | — | D1 | 43.0 |
| CLOUD-004 | Criptografia e chaves | P0 | 0/10 | — | KMS · Key Vault Keys · Cloud KMS · OCI Vault KMS | AWS EXEC/API; AZ EXEC/API; GCP API; OCI EXEC/API | — | ThemisAI | — | — | D1 | 42.5 |
| CLOUD-005 | Redes e isolamento | P0 | 0/10 | — | VPC/subnets/SG · VNet/subnets/NSG · VPC/firewall rules · VCN/subnets/security lists | Principalmente API; Docker sem equivalência total de rede | — | AWS-Project, Enterprise-Automation | — | — | D1 | 55.0 |
| CLOUD-006 | Infraestrutura como código | P0 | 3/10 | Accenture, Bunge, Stefanini | Terraform AWS Provider · azurerm provider · google provider · oci provider | AWS/AZ/GCP/OCI control plane; compatibilidade variável | — | AWS-Project, Enterprise-Automation | `test_dbre.py` | pr17 | D3 | 66.5 |
| CLOUD-007 | Inventário de recursos | P0 | 0/10 | — | Resource Groups Tagging API/Explorer · Azure Resource Graph · Cloud Asset Inventory · Search/Compartments | AWS tagging/Explorer API; Azure Resource Graph API; GCP Cloud Asset Inventory GAP; OCI parcial | — | AWS-Project | `test_catalog_inventory.py`, `test_consolidation.py`, `test_reaudit.py` | catalog_v2, pr04, pr20 | D3 | 44.5 |
| CLOUD-008 | Tags e metadados | P0 | 0/10 | — | Tagging API · ARM tags · GCP labels · Defined/freeform tags | AWS/AZ/GCP/OCI parcial por serviço | — | AWS-Project | — | — | D0 | 18.5 |
| CLOUD-009 | Funções serverless | P0 | 4/10 | Bunge, Coupa, Stefanini, SysMap | Lambda · Azure Functions · Cloud Functions · OCI Functions | AWS EXEC Docker; AZ EXEC Docker; GCP API somente; OCI EXEC Fn | — | CreditScore, RiskCredit | `test_serverless.py` | pr19 | D3 | 88.3 |
| CLOUD-010 | Container serverless | P0 | 3/10 | Coupa, Stefanini, TTEC Digital | ECS/Fargate · Azure Container Apps · Cloud Run · OCI Functions (não equivalente completo) | AWS ECS EXEC Docker; AZ Container Apps EXEC Docker; GCP Cloud Run EXEC Docker; OCI Functions EXEC | — | Argus, OmniMind, RetentIQ | `test_serverless.py` | pr19 | D3 | 82.5 |
| CLOUD-011 | API gateway | P0 | 0/10 | — | API Gateway HTTP/REST · API Management · API Gateway · API Gateway OCI | AWS API + integração Lambda; AZ APIM gateway subset; GCP GAP; OCI GAP | — | CreditScore, QualityFabric-QA | — | — | D1 | 43.0 |
| CLOUD-012 | Containers e imagens | P0 | 2/10 | Accenture, Bunge | ECR/ECS · ACR/Container Apps · Artifact Registry/Cloud Run · OCIR | AWS ECR Docker; AZ ACR Docker; GCP Artifact Registry GAP; OCI OCIR Docker | — | AWS-Project, Enterprise | `test_image_scan.py`, `test_k8s.py`, `test_supply_chain.py` | pr29, pr32, supply_chain_2026_12_08 | D3 | 76.7 |
| CLOUD-013 | Filas e DLQ | P0 | 4/10 | Coupa, Egen, Stefanini, TTEC Digital | SQS · Service Bus · Pub/Sub · OCI Queue | Todos têm data plane documentado (sem mesma semântica) | floci-oci 0.8.0 (OCI Queue com DLQ) | Argus, RetentIQ | `test_aws_data.py`, `test_catalog_inventory.py`, `test_consolidation.py`, `test_gcp_pubsub.py`, `test_oci_queue.py`, `test_reaudit.py`, `test_storage.py` | floci_multicloud_2026_12_08, floci_sweep_2026_12_08, pr02, pr03, pr20, pr31 | D3 | 72.3 |
| CLOUD-014 | Eventos pub/sub | P0 | 4/10 | Coupa, Egen, Stefanini, TTEC Digital | SNS/EventBridge · Event Grid · Pub/Sub/Eventarc · Notifications/Events | AWS EXEC/API; AZ Event Grid API entregas HTTP; GCP Eventarc API delivery; OCI Events API | floci-gcp 0.13.0 (Pub/Sub) | Argus, RetentIQ | `test_activity_gold.py`, `test_activity_medallion.py`, `test_catalog_inventory.py`, `test_consolidation.py`, `test_customer_activity.py`, `test_gcp_pubsub.py`, `test_storage.py` | floci_multicloud_2026_12_08, pr02, pr03, pr06, pr07, pr08, pr16, pr20 | D3 | 88.3 |
| CLOUD-015 | Banco relacional Postgres | P0 | 0/10 | — | RDS PostgreSQL · Azure Database for PostgreSQL Flexible · Cloud SQL PostgreSQL · OCI Database with PostgreSQL | Todos EXEC PostgreSQL Docker | PostgreSQL 16, Flyway 10.10 | Argus, Enterprise | `test_dbre.py` | pr14, pr17 | D3 | 65.0 |
| CLOUD-016 | NoSQL documental | P0 | 0/10 | — | DynamoDB · Cosmos DB NoSQL · Firestore · OCI NoSQL Database (GAP) | AWS API engine; AZ EXEC embutido; GCP EXEC/API; OCI GAP | — | CreditScore, RetentIQ | `test_adf_runner.py`, `test_aws_data.py`, `test_credit_bridge.py`, `test_de_lab.py`, `test_git_dr.py`, `test_reaudit.py` | azure_real_2026_12_09, de_lab_proof_2026_12_09, floci_sweep_2026_12_08, pr31 | D3 | 65.0 |
| CLOUD-017 | SQL analytics serverless | P0 | 6/10 | Coupa, Egen, Itaú, Stefanini, SysMap, TTEC Digital | Athena · Synapse serverless/Fabric SQL (GAP) · BigQuery · OCI Autonomous Data Warehouse (GAP) | AWS Athena EXEC via DuckDB; AZ GAP; GCP BigQuery EXEC via DuckDB; OCI GAP | — | Argus | `test_incremental_sql.py` | pr13 | D3 | 87.5 |
| CLOUD-018 | Logs e métricas | P0 | 1/10 | Bunge | CloudWatch Logs/Metrics · Azure Monitor/Log Analytics · Cloud Logging/Monitoring · OCI Logging/Monitoring | API nos quatro; GCP/AZ consultas em subconjunto | Prometheus 2.55, Alertmanager 0.27, Loki 3.2, Promtail 3.2, Grafana 11.3 | AWS-Project, ThemisAI | `test_platform.py`, `test_tracing.py`, `test_workload_loadgen.py` | pr15, pr16 | D3 | 62.8 |
| CLOUD-019 | Dashboard web unificado | P0 | 0/10 | — | AWS Console (referência) · Azure Portal (referência) · Cloud Console (referência) · OCI Console (referência) | Floci UI tem quatro provedores; sem inventário projeto/custos combinados | — | AWS-Project | `test_catalog_inventory.py`, `test_consolidation.py`, `test_customer360.py`, `test_dashboard.py`, `test_market_matrix.py`, `test_reaudit.py` | catalog_v2, pr04, pr05, pr08, pr12, pr16, pr28 | D3 | 36.5 |
| CLOUD-020 | Streams Kafka | P1 | 1/10 | Egen | MSK/Kinesis · Event Hubs Kafka · Managed Kafka/PubSub · OCI Streaming | AWS MSK Docker Redpanda; AZ EH Kafka opt-in; GCP Managed Kafka parcial; OCI streaming API | Redpanda 24.2 (API Kafka) | Argus, RetentIQ | `test_activity_stream.py`, `test_adf_runner.py`, `test_credit_bridge.py`, `test_customer_activity.py`, `test_de_lab.py`, `test_git_dr.py` | azure_real_2026_12_09, de_lab_proof_2026_12_09, pr18 | D3 | 70.8 |
| CLOUD-021 | Workflows de orquestração | P1 | 1/10 | Stefanini | Step Functions · Logic Apps/Durable Functions · Cloud Workflows · OCI Functions + Scheduler | AWS Step Functions EXEC interpretador; AZ Logic Apps GAP; GCP Workflows GAP; OCI GAP | — | Argus, CreditScore | — | — | D1 | 60.8 |
| CLOUD-022 | Agendadores | P1 | 0/10 | — | EventBridge Scheduler · Logic Apps/Functions Timer · Cloud Scheduler · OCI Events/Scheduler parcial | AWS Scheduler API; AZ Timer Functions candidate; GCP Scheduler EXEC tick; OCI parcial | — | Argus | — | — | D1 | 42.5 |
| CLOUD-023 | Event streaming deliveries | P1 | 2/10 | Stefanini, TTEC Digital | Kinesis Firehose · Event Hubs Capture · Dataflow streaming (GAP) · OCI Streaming | AWS Firehose API com entrega S3; AZ EH data plane; GCP Dataflow GAP; OCI Streaming API | — | Argus | — | — | D1 | 42.2 |
| CLOUD-024 | Data Catalog | P1 | 3/10 | Egen, Itaú, SysMap | Glue Data Catalog/Lake Formation · Purview (GAP) · Dataplex (GAP) · OCI Data Catalog (GAP) | AWS Glue Catalog API; governança parcial; outros GAP | — | Argus, ThemisAI | — | — | D1 | 60.5 |
| CLOUD-025 | ETL/ELT batch | P1 | 5/10 | Egen, Itaú, Stefanini, SysMap, TTEC Digital | Glue Jobs · Azure Data Factory · Dataflow/Dataproc · OCI Data Integration | Glue catálogo API, Jobs não atestados; ADF GAP; Dataflow GAP; OCI GAP | — | Argus | `test_activity_stream.py`, `test_customer_activity.py`, `test_incremental_sql.py` | pr13, pr18 | D3 | 73.7 |
| CLOUD-026 | Warehouse analítico | P1 | 5/10 | Coupa, Egen, Stefanini, SysMap, TTEC Digital | Redshift/Redshift Serverless · Synapse Dedicated/SQL Fabric · BigQuery · Autonomous DB/ADW | AWS Redshift API parcial; AZ GAP; GCP BigQuery EXEC DuckDB; OCI GAP | — | Argus | — | — | D1 | 71.7 |
| CLOUD-027 | Data Lakehouse | P1 | 2/10 | ATRA, Egen | S3 + Delta/Iceberg · ADLS + Databricks/Fabric · GCS + BigLake/Iceberg · Object Storage + Spark | Armazenamentos EXEC; Databricks/Fabric/BigLake não emulados plenamente | — | Argus | `test_activity_gold.py`, `test_activity_medallion.py`, `test_activity_stream.py`, `test_adf_runner.py`, `test_credit_bridge.py`, `test_customer360.py`, `test_customer_activity.py`, `test_de_lab.py`, `test_git_dr.py` | azure_real_2026_12_09, de_lab_proof_2026_12_09, pr06, pr07, pr08, pr12, pr16, pr18 | D3 | 64.2 |
| CLOUD-028 | Data Integration e migração | P1 | 0/10 | — | DMS · Azure DMS · Datastream · OCI GoldenGate | AWS DMS API candidata/parcial; demais GAP | — | Argus, Enterprise | — | — | D1 | 43.0 |
| CLOUD-029 | NoSQL chave-valor | P1 | 0/10 | — | DynamoDB · Cosmos DB Table API · Firestore · OCI NoSQL GAP | AWS engine/API; AZ table/Cosmos; GCP Firestore; OCI GAP | — | CreditScore | `test_aws_data.py`, `test_reaudit.py` | floci_sweep_2026_12_08, pr31 | D3 | 44.5 |
| CLOUD-030 | Redis cache | P1 | 0/10 | — | ElastiCache · Azure Cache for Redis · Memorystore · OCI Cache | AWS Docker Redis/Valkey; AZ Docker Valkey; GCP GAP; OCI GAP | — | RetentIQ | — | — | D1 | 42.5 |
| CLOUD-031 | Pesquisa textual e vetorial | P1 | 0/10 | — | OpenSearch/S3 Vectors · Azure AI Search · Vertex AI Search · OCI Search | AWS OpenSearch Docker + S3 Vectors API; AZ AI Search cobertura parcial; GCP GAP; OCI GAP | — | OmniMind | — | — | D1 | 42.5 |
| CLOUD-032 | Kubernetes gerenciado | P1 | 3/10 | Accenture, Bunge, Egen | EKS · AKS · GKE · OKE | Todos mapeados a k3s; AKS pode falhar no Floci UI; GKE/OKE local | — | AWS-Project, Enterprise | `test_k8s.py` | pr29 | D3 | 66.5 |
| CLOUD-033 | VMs compute | P1 | 0/10 | — | EC2 · Azure VMs · Compute Engine · OCI Compute | AWS Docker; AZ Mock/Docker opcional; GCP Compute API candidata; OCI Compute GAP | — | Enterprise | — | — | D1 | 42.5 |
| CLOUD-034 | Load balancers e ingress | P1 | 0/10 | — | ALB/NLB · Application Gateway/Front Door · Cloud Load Balancing · OCI Load Balancer | AWS ALB management; AZ networking parcial; GCP networking API candidata; OCI parcial | HAProxy 3.0 | AWS-Project | `test_loadbalancer.py`, `test_reaudit.py` | pr22 | D3 | 44.5 |
| CLOUD-035 | Registry CI/CD | P1 | 3/10 | Accenture, Bunge, Stefanini | CodeBuild/CodePipeline · Azure DevOps Pipelines · Cloud Build · OCI DevOps | AWS CodeBuild Docker; AZ DevOps Cloud não emulado; GCP Cloud Build GAP; OCI GAP | — | AWS-Project, QualityFabric-QA | `test_adf_runner.py`, `test_ci.py`, `test_credit_bridge.py`, `test_de_lab.py`, `test_git_dr.py` | azure_real_2026_12_09, de_lab_proof_2026_12_09, pr30 | D3 | 82.5 |
| CLOUD-036 | Auditoria | P1 | 0/10 | — | CloudTrail · Azure Activity Log · Cloud Audit Logs · OCI Audit | AWS CloudTrail API/log files; AZ Activity Log; GCP Cloud Logging pode receber logs; OCI logging | — | AWS-Project, ThemisAI | `test_governance_gate.py` | pr10 | D3 | 57.0 |
| CLOUD-037 | Policies compliance | P1 | 0/10 | — | AWS Config/WAF/Inspector · Azure Policy/Defender · Organization Policy/SCC · OCI Cloud Guard | AWS Config/WAF API; AZ Policy aplicação deny/audit; GCP Policy parcial; OCI governance | — | ThemisAI | `test_governance_gate.py`, `test_image_scan.py`, `test_supply_chain.py` | pr10, pr32, supply_chain_2026_12_08 | D3 | 44.5 |
| CLOUD-038 | OpenTelemetry tracing | P1 | 0/10 | — | X-Ray · Application Insights · Cloud Trace · OCI APM | AWS X-Ray API parcial; demais GAP ou logs | Jaeger 1.62 (OpenTelemetry) | AWS-Project | `test_platform.py` | pr15, pr16 | D3 | 44.5 |
| CLOUD-039 | FinOps custos | P1 | 0/10 | — | Cost Explorer/Budgets · Azure Cost Management · Cloud Billing · OCI Cost Analysis | AWS API estimada; GCP Billing project metadata; AZ/OCI parcial | — | AWS-Project | `test_finops.py` | pr26 | D3 | 44.5 |
| CLOUD-040 | Policy as code | P1 | 0/10 | — | IAM Policies/Config · Azure Policy · OPA/Rego/GCP IAM · OCI Governance Rules | Floci service policy varia; OPA local disponível | — | ThemisAI | — | — | D0 | 18.5 |
| CLOUD-041 | GitOps multi-cluster | P1 | 1/10 | Accenture | ArgoCD Flux · Flux GitOps · ArgoCD · ArgoCD | Open-source sobre K8s real do emulador | — | AWS-Project | — | — | D0 | 24.3 |
| CLOUD-042 | MLOps experiment registry | P1 | 3/10 | ATRA, Asaas, Coupa | SageMaker Model Registry · Azure ML · Vertex AI · OCI Data Science | AWS SageMaker API parcial; AZ/GCP/OCI GAP para registries | — | Argus, RiskCredit | `test_credit_metrics.py`, `test_credit_risk_lab.py`, `test_mlops.py`, `test_model_manifest.py` | credit_risk_2026_12_08, notebooks_credit_risk_2026_12_08, pr09, pr21 | D3 | 74.5 |
| CLOUD-043 | Serviço de inferência | P1 | 3/10 | ATRA, Asaas, Coupa | Lambda/SageMaker Endpoint · Azure ML online endpoint · Vertex AI Endpoint · OCI Model Deployment | AWS Lambda EXEC; SageMaker API/control parcial; AZ/GCP/OCI GAP | — | CreditScore, RiskCredit | `test_credit_metrics.py`, `test_credit_risk_lab.py`, `test_mlops.py`, `test_model_manifest.py`, `test_workload_loadgen.py` | credit_risk_2026_12_08, notebooks_credit_risk_2026_12_08, pr09, pr15, pr16, pr21 | D3 | 82.5 |
| CLOUD-044 | LLM e agentes | P1 | 0/10 | — | Bedrock · Azure AI Foundry/Azure OpenAI · Vertex AI Gemini · OCI Generative AI | AWS Bedrock Runtime stub; demais GAP | — | OmniMind, ThemisAI | `test_rag.py`, `test_rag_windows.py` | pr24, rag_study_2026_12_08 | D3 | 49.0 |
| CLOUD-045 | Dashboard executivo real | P1 | 1/10 | Itaú | QuickSight · Power BI/Fabric · Looker/Looker Studio · Oracle Analytics | QuickSight metadata only; os outros dashboards não são emulados plenamente | Grafana 11.3 sobre PostgreSQL 16 | AWS-Project, Argus | `test_bi.py` | pr27 | D3 | 54.8 |
| CLOUD-046 | Embedded analytics | P1 | 0/10 | — | QuickSight embedding · Power BI Embedded · Looker Embed · OCI Analytics | AWS metadata embed page limitada; demais GAP | — | Argus | — | — | D0 | 18.5 |
| CLOUD-047 | Orquestração Airflow | P2 | 2/10 | Egen, Stefanini | MWAA · Azure Data Factory · Cloud Composer · OCI Data Integration | AWS MWAA Docker Airflow; ADF GAP; GCP Composer GAP; OCI GAP | — | Argus | `test_adf_runner.py`, `test_credit_bridge.py`, `test_de_lab.py`, `test_git_dr.py` | azure_real_2026_12_09, de_lab_proof_2026_12_09 | D3 | 64.2 |
| CLOUD-048 | Spark gerenciado | P2 | 3/10 | ATRA, Egen, TTEC Digital | EMR / EMR Serverless · Azure Databricks · Dataproc · OCI Data Flow | AWS EMR control-plane (não Spark on EKS); outros GAP | — | Argus | `test_adf_runner.py`, `test_credit_bridge.py`, `test_de_lab.py`, `test_git_dr.py` | azure_real_2026_12_09, de_lab_proof_2026_12_09 | D3 | 54.0 |
| CLOUD-049 | Streaming analytics | P2 | 2/10 | Stefanini, TTEC Digital | Managed Apache Flink · Azure Stream Analytics · Dataflow streaming · OCI Stream Analytics | AWS Flink Docker real; Azure/GCP/OCI não atestados | — | Argus, RetentIQ | — | — | D1 | 66.7 |
| CLOUD-050 | Governança dados | P2 | 1/10 | Egen | Lake Formation · Microsoft Purview · Dataplex · OCI Data Catalog | AWS Lake Formation API; outros GAP | — | Argus, ThemisAI | `test_adf_runner.py`, `test_credit_bridge.py`, `test_de_lab.py`, `test_git_dr.py` | azure_real_2026_12_09, de_lab_proof_2026_12_09 | D3 | 62.8 |
| CLOUD-051 | Feature Store | P2 | 1/10 | Asaas | SageMaker Feature Store · Azure ML Feature Store · Vertex AI Feature Store · OCI Feature Store | Não confirmado runtime funcional ponta a ponta | — | Argus, RiskCredit | — | — | D0 | 36.8 |
| CLOUD-052 | Document AI / OCR | P2 | 0/10 | — | Textract · Azure AI Document Intelligence · Document AI · OCI Document Understanding | AWS Textract stub; outros GAP | — | OCR, OmniMind | — | — | D0 | 31.0 |
| CLOUD-053 | Visão computacional | P2 | 0/10 | — | Rekognition · Azure AI Vision · Vision AI · OCI Vision | AWS reconhecimento stub/parcial; demais GAP | — | Computer Vision, OCR | — | — | D0 | 31.0 |
| CLOUD-054 | Vector search | P2 | 0/10 | — | S3 Vectors/OpenSearch · Azure AI Search Vector · Vertex AI Vector Search · OCI Vector Search | AWS S3 Vectors API cosine + OpenSearch Docker; AZ AI Search parcial; GCP GAP | — | OmniMind | — | — | D1 | 42.5 |
| CLOUD-055 | Threat detections | P2 | 0/10 | — | GuardDuty/Inspector/Security Hub · Defender for Cloud · Security Command Center · OCI Cloud Guard | AWS APIs de simulação; AZ/GCP/OCI GAP | — | ThemisAI | — | — | D1 | 30.5 |
| CLOUD-056 | Backup e recovery | P2 | 0/10 | — | AWS Backup · Azure Backup · Backup and DR · OCI Backup | AWS Backup job lifecycle simulado; demais GAP | — | Enterprise | `test_chaos.py`, `test_dbre.py` | pr14, pr17, pr25 | D3 | 36.5 |
| CLOUD-057 | WAF/CDN | P2 | 0/10 | — | WAFv2/CloudFront · Azure WAF/Front Door · Cloud Armor/Cloud CDN · OCI WAF | AWS WAF/CloudFront API; demais GAP | — | AWS-Project | — | — | D1 | 30.5 |
| CLOUD-058 | Autoscaling | P2 | 0/10 | — | Karpenter/EKS HPA · AKS HPA/KEDA · GKE HPA · OKE HPA | Kubernetes HPA local real parcialmente; autoscaler cloud não | — | AWS-Project | `test_k8s.py` | pr29 | D3 | 36.5 |
| CLOUD-059 | Semantic layer e dbt | P2 | 0/10 | — | Athena/QuickSight semantic · Fabric semantic model · Looker semantic model · OCI Analytics | Provedores BI não emulados integralmente | — | Argus | — | — | D0 | 18.5 |
| CLOUD-060 | Cloud BI custo/licença | P2 | 0/10 | — | QuickSight editions · Fabric capacity/licensing · Looker licensing · Oracle Analytics | Não emulado como cobrança real | — | AWS-Project | — | — | D0 | 18.5 |
| CLOUD-061 | Serverless observability | P2 | 0/10 | — | CloudWatch/Lambda Powertools · App Insights · Cloud Trace · OCI APM | Métricas em parte via Floci; tracing OTel separado | — | AWS-Project | — | — | D0 | 18.5 |
| CLOUD-062 | Policy multi-account | P2 | 0/10 | — | Organizations/Control Tower · Management Groups · Resource Manager/Folders · OCI Organizations | AWS Floci Organizations API; AZ mgmt groups API; GCP project; OCI organizations | — | ThemisAI | — | — | D1 | 30.5 |

## Vagas da amostra

| ID | Empresa | Cargo | Família | Publicação | Requisitos (adendo) | URL |
| --- | --- | --- | --- | --- | --- | --- |
| J01 | Bunge | DevOps Engineer | DevOps Engineer | 2026-11-12 | AWS, Azure, GCP, Docker, Kubernetes, Terraform, CloudFormation, pipelines, Ansible, Datadog, segurança e serverless. | <https://jobs.bunge.com/job/Sao-Paulo-DevOps-Engineer-SP-05423-010/1447719433/www.bunge.com.br> |
| J02 | Accenture | DevOps/Cloud Platform Engineer Pleno | Platform Engineer | — | AWS/Azure/GCP, Docker, Kubernetes/OpenShift, GitHub Actions, ArgoCD, Azure DevOps e Terraform obrigatório. | <https://accenture.wd103.myworkdayjobs.com/AccentureCareers/job/Brasilia-Parque-Cidade-Corporate/DevOps-Engineer---Cloud-Platform-Engineer-Pl_R00341123> |
| J03 | SysMap | Engenheiro de Dados SR | Data Engineer | — | Amazon S3, AWS Glue, Redshift, Lambda e Athena. | <https://gruposysmap.gupy.io/jobs/12770496?jobBoardSource=gupy_public_page> |
| J04 | Itaú | Engenharia de Analytics SR | Analytics Engineer | — | SQL, Python, Power BI/QuickSight, Athena, Glue e S3. | <https://carreirasinternasitau.gupy.io/job/eyJqb2JJZCI6MTI4Njk2MjQsInNvdXJjZSI6Imd1cHlfcG9ydGFsIn0%3D> |
| J05 | Stefanini | Engenheiro de Dados Sênior GCP | Data Engineer | — | BigQuery, Cloud Composer/Airflow, Dataflow, Cloud Run, Cloud Functions, Cloud Workflows, Eventarc, Pub/Sub, Python/SQL, Terraform e CI/CD. | <https://stefanini.gupy.io/jobs/12818260> |
| J06 | TTEC Digital | Senior Data Engineer | Data Engineer | — | BigQuery, GCS, Dataflow, Pub/Sub, Cloud Run, Dataproc. | <https://jobs.lever.co/ttecdigital/d019f79f-3a30-4827-8b5e-9c574e8e26b8> |
| J07 | Egen | Principal Data Architect Multi-Cloud GCP/Azure | Data Architect | — | BigQuery, GCS, BigLake, Dataplex, Synapse, Microsoft Fabric, ADLS Gen2, Azure Databricks, Composer/ADF/Airflow, Event Hubs/Kafka/PubSub, GKE/AKS. | <https://jobs.lever.co/egen/e588df07-2d96-41ac-889d-412e236fe8ef> |
| J08 | Asaas | MLOps Engineer Sênior | MLOps Engineer | — | SageMaker, features, modelo e inferência real-time. | <https://asaas.gupy.io/jobs/12737733?jobBoardSource=gupy_public_page> |
| J09 | ATRA | Engenheiro de IA SR | AI Engineer | — | AWS/Azure/GCP, MLflow/Kubeflow, Databricks/Azure ML/Vertex AI/SageMaker. | <https://www.atra.com.br/carreiras/engenheiroa-de-ia-sr> |
| J10 | Coupa | AI Engineer | AI Engineer | — | Vertex AI, BigQuery, Cloud Functions, Cloud Run, Pub/Sub, Vertex AI Pipelines. | <https://jobs.lever.co/coupa/7d447365-bf22-40e5-9fbd-df6abd9718be> |
