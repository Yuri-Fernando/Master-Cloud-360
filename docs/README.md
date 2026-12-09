# Documentação do AWS-Project e do Master Cloud 360

| Preciso de | Onde consultar |
| --- | --- |
| Entender o projeto inteiro: arquitetura, domínios, resultados e limites | [Visão técnica definitiva](CLOUD360_VISAO_TECNICA.md) e [comparativo com a baseline 99d199b](audit/REAUDITORIA_COMPARATIVO.md) |
| Consultar o planejamento detalhado até o MCP das nuvens | [Plano mestre](../CLOUD360_PLANO_MESTRE.md) e [retomada pelo Codex](../CODEX_CONTINUIDADE_CLOUD360.md) |
| Consultar o que foi entregue desde o F0 | [Histórico de execução](../CLOUD360_HISTORICO_EXECUCAO.md) |
| Retomar o trabalho e entender o estado | [Arquivo mestre](progress/CLOUD360_MASTER.md), [status](progress/CLOUD360_STATUS.md), [changelog](progress/CLOUD360_CHANGELOG.md) e [decisões](progress/CLOUD360_DECISION_LOG.md) |
| Rodar o laboratório local de storage | [S3 e Blob](runbooks/cloud360/STORAGE_FLOCI.md), [GCS e Pub/Sub](runbooks/cloud360/GCP_FLOCI.md) e [matriz por operação](audit/FLOCI_SERVICE_MATRIX.md) |
| Consultar o catálogo e o inventário local | [Runbook PR-04](runbooks/cloud360/CATALOG_INVENTORY.md) |
| Abrir o painel local e consultar os endpoints | [Dashboard PR-05](runbooks/cloud360/DASHBOARD_LOCAL.md) |
| Executar a jornada de atividade RetentIQ → Argus | [Runbook PR-06](runbooks/cloud360/CUSTOMER_ACTIVITY.md) |
| Transformar a atividade Bronze em Silver e Gold | [Runbook PR-07](runbooks/cloud360/ACTIVITY_MEDALLION.md) |
| Estudar e demonstrar risco de crédito: avaliação do modelo, drift, SHAP, governança e rollback | [Credit Risk Lifecycle Lab](labs/credit_risk/README.md), [guia de estudo](labs/credit_risk/INTERVIEW_STUDY_GUIDE.md) e [roteiro de demo](labs/credit_risk/PUBLIC_DEMO_SCRIPT.md) |
| Estudar e demonstrar engenharia de dados Azure/Databricks: medallion, CDC, streaming, ADF, Unity Catalog, recuperação Delta | [DE Lab](labs/de_lab/README.md), [guia de estudo](labs/de_lab/ESTUDO_DE_AZURE_DATABRICKS.md) e [sessão Azure real](labs/de_lab/AZURE_REAL_SESSION.md) |
| Validar o manifesto RiskCredit → Credit Score | [Runbook PR-09](runbooks/cloud360/MODEL_MANIFEST.md) |
| Validar decisões de governança Themis | [Runbook PR-10](runbooks/cloud360/THEMIS_GOVERNANCE.md) |
| Consultar o Cloud 360 por MCP local | [Runbook PR-11](runbooks/cloud360/MCP_LOCAL.md) |
| Executar a demo Customer360 em um comando | [Runbook PR-12](runbooks/cloud360/CUSTOMER360.md) |
| Subir observabilidade, rodar carga e o AIOps local | [Runbook PR-15](runbooks/cloud360/OBSERVABILITY_AIOPS.md) e [runbooks SRE](runbooks/cloud360/SRE_RUNBOOKS.md) |
| Migrações Flyway e IaC PostgreSQL no Floci | [Runbook DBRE/IaC](runbooks/cloud360/DBRE_IAC.md) |
| Stream Redpanda → Argus → Spark/Delta → Customer360 | [Runbook stream](runbooks/cloud360/STREAM_DELTA.md) |
| Lab A serverless (Lambda, Cloud Run, Azure Functions) | [Runbook Lab A](runbooks/cloud360/SERVERLESS_LAB_A.md) |
| Floci OCI: Object Storage, Queue e inventário | [Runbook OCI](runbooks/cloud360/OCI_FLOCI.md) |
| Lab E MLOps: registro assinado, gate, rollback e drift | [Runbook Lab E](runbooks/cloud360/MLOPS_LAB_E.md) |
| Balanceamento com HAProxy, failover e drenagem | [Runbook balanceamento](runbooks/cloud360/LOAD_BALANCER.md) |
| Multi-tenant: quotas por plano e vizinho barulhento | [Runbook multi-tenant](runbooks/cloud360/MULTI_TENANT.md) |
| RAG governado sem LLM: índice por tenant, citações, quarentena e PII | [Runbook RAG](runbooks/cloud360/RAG_GOVERNED.md) |
| Chaos controlado e drill de backup/restore (RPO e RTO) | [Runbook chaos](runbooks/cloud360/CHAOS_RECOVERY.md) |
| FinOps: consumo medido e custo hipotético por arquitetura, tenant e inferência | [Runbook FinOps](runbooks/cloud360/FINOPS.md) |
| BI no Grafana sobre o Gold e as provas, leitor somente SELECT | [Runbook BI](runbooks/cloud360/BI.md) |
| CI do Cloud 360 (cópia limpa do commit e GitHub Actions) | [Runbook](runbooks/cloud360/CI.md) |
| Lab C em k3s: rollout, rollback, self-healing, drift e HPA | [Runbook](runbooks/cloud360/K8S_LAB.md) |
| SQS e DynamoDB no Floci AWS pelo boto3 | [Runbook](runbooks/cloud360/AWS_DATA_PLANE.md) |
| Scan offline de vulnerabilidades das imagens do lab | [Runbook](runbooks/cloud360/IMAGE_SCAN.md) |
| Kits de deploy AWS, Google Cloud e Azure e seção Nuvens | [Runbook](runbooks/cloud360/CLOUD_DEPLOY_KITS.md) |
| Vitrine pública na VPS Oracle: arquitetura, segurança, observabilidade, backup e rollback | [Runbook](runbooks/cloud360/ORACLE_SHOWCASE.md) |
| ADWIN e detecção de drift no AIOps | [Runbook](runbooks/cloud360/AIOPS_DRIFT.md) |
| Referências do megaprompt com licença, consumidor e decisão de clone | [Referências](integrations/CLOUD360_REFERENCES.md) |
| Matriz de mercado e vagas (semente × amostra de 10 vagas × módulos provados) | [Runbook](runbooks/cloud360/MARKET_MATRIX.md) e [matriz](market/CLOUD360_MARKET_MATRIX.md) |
| Ver a integração global e a prontidão para o gate MCP | [Auditoria de integração](audit/INTEGRATION_AUDIT.md) e [prontidão MCP F0–F18](audit/MCP_READINESS.md); contratos e checklist da sessão conjunta em [MCP_CONNECTION_CONTRACTS](audit/MCP_CONNECTION_CONTRACTS.md) |
| Acompanhar as etapas antes do MCP das nuvens | [Checklist pré-cloud](runbooks/cloud360/PRE_CLOUD.md) |
| Saber o que é real, emulado ou sintético, e o que foi reexecutado | [Auditoria de capacidades e segurança](audit/CAPABILITY_AUDIT.md), gerada por `py -3.10 -B -m tools.capability_audit --markdown docs/audit/CAPABILITY_AUDIT.md` |
| Ver estudos experimentais do AIOps e da recuperação do RAG | [AIOPS_STUDY](audit/AIOPS_STUDY.md) e [RAG_RETRIEVAL_STUDY](audit/RAG_RETRIEVAL_STUDY.md) |
| Conferir SBOM, licenças, endurecimento por serviço e o restore do backup | [SUPPLY_CHAIN](audit/SUPPLY_CHAIN.md) e `py -3.10 -B -m tools.oracle_restore` |
| Preparar mudanças na infraestrutura real que dependem de autorização | [Endurecimento do Coolify](runbooks/cloud360/COOLIFY_HARDENING_PROPOSAL.md) e [limpeza do projeto GCP](runbooks/cloud360/GCP_LAB_CLEANUP.md) |
| Auditar a baseline e conferir resultados | [Baseline AWS](audit/BASELINE_AS_BUILT.md) e [índice de evidências Cloud 360](evidence/cloud360/index.json) |
| Registrar documentos recebidos | [Inbox local](../handoff/README.md), [histórico de contexto](context/ROOT_CONTEXT_CHANGELOG.md) e [conflitos](context/CONFLICTS_AND_DECISIONS.md) |
| Consultar o índice privado de clones | [Integração Jarvis](integrations/JARVIS_WORKSPACE.md) |
| Consultar documentação histórica do projeto AWS | [Guia de estudo](GUIA_DE_ESTUDO.md), [matriz AWS anterior](floci-compat-matrix.md), [sessões AWS](AWS_REAL_SESSION.md) e [planos históricos](plans/) |

A raiz concentra os pontos de entrada, o código e a configuração.
A documentação versionada fica em `docs/`. Anexos recebidos e evidências
locais completas ficam em caminhos ignorados pelo Git.
