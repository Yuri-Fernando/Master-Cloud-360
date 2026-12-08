# Master Cloud 360 · Arquivo mestre

**Versão de trabalho** AWS-Project v0.4.0 + PR-15 em desenvolvimento
**Baseline** `main@f26489b14b6892c026d9749f21764f5a6fc2afb5`
**Branch local** `feat/cloud360-pr15-platform-core`
**Orçamento autorizado em nuvem real** R$ 0

[Plano mestre na raiz](../../CLOUD360_PLANO_MESTRE.md) · [Retomada pelo Codex](../../CODEX_CONTINUIDADE_CLOUD360.md) · [Histórico de execução](../../CLOUD360_HISTORICO_EXECUCAO.md)

A cada sessão, registre aqui a etapa, a referência Git, o resultado e o
próximo passo. As entradas datadas ficam no changelog e no histórico Git.
Use [status](CLOUD360_STATUS.md) para bloqueios, [decisões](CLOUD360_DECISION_LOG.md)
para escolhas técnicas, [contexto](../context/ROOT_CONTEXT_CHANGELOG.md) para
novas fontes e [evidências](../evidence/cloud360/index.json) para testes.

| Sessão | Entrega | Evidência | Continuação |
| --- | --- | --- | --- |
| 2026-11-23 | F0 · PR-00 contexto/auditoria e PR-01 registro local Jarvis | [Baseline](../audit/BASELINE_AS_BUILT.md), [inventário Jarvis](../integrations/JARVIS_WORKSPACE.md) e índice de evidências | PR-02 · retestar baseline Floci AWS e provar Blob no Floci Azure por SDK |
| 2026-11-24 | PR-02 · S3 PASS · data plane local, Blob PASS · data plane local e reorganização da raiz | [Matriz](../audit/FLOCI_SERVICE_MATRIX.md) e [evidências](../evidence/cloud360/index.json) | PR-03 · validar GCS e Pub/Sub no Floci GCP |
| 2026-11-24 | PR-03 · GCS PASS e Pub/Sub PASS | [Runbook](../runbooks/cloud360/GCP_FLOCI.md) e [evidências](../evidence/cloud360/index.json) | PR-04 · preparar catálogo e inventário com evidências verificadas |
| 2026-11-24 | PR-04 · prévia v1, carga v2 pendente e inventário local 3/3 | [Runbook](../runbooks/cloud360/CATALOG_INVENTORY.md) e [evidências](../evidence/cloud360/index.json) | PR-05 · preparar a leitura do catálogo e do inventário para o dashboard, com v2 pendente |
| 2026-11-24 | PR-05 · dashboard e API de leitura local | [Runbook](../runbooks/cloud360/DASHBOARD_LOCAL.md) e [evidências](../evidence/cloud360/index.json) | PR-06 · primeira integração autoral, com catálogo v2 pendente |
| 2026-11-24 | PR-06 · RetentIQ → Pub/Sub → Argus Bronze | [Runbook](../runbooks/cloud360/CUSTOMER_ACTIVITY.md) e [evidências](../evidence/cloud360/index.json) | Evoluir a integração para Silver/Gold |
| 2026-11-25 | PR-07 · atividade RetentIQ → Bronze → Silver → Gold | [Runbook](../runbooks/cloud360/ACTIVITY_MEDALLION.md) e [evidências](../evidence/cloud360/index.json) | Expor os agregados no dashboard de dados |
| 2026-11-25 | PR-08 · compras Gold no dashboard | [Runbook](../runbooks/cloud360/DASHBOARD_LOCAL.md#gold-retentiq) e [evidências](../evidence/cloud360/index.json) | Validar localmente o contrato de manifesto RiskCredit → Credit Score |
| 2026-11-30 | PR-09 · manifesto RiskCredit → Credit Score e paridade local | [Runbook](../runbooks/cloud360/MODEL_MANIFEST.md) e [evidências](../evidence/cloud360/index.json) | Validar a decisão de governança do Themis em uma integração local antes de iniciar MCP |
| 2026-11-30 | PR-10 · contrato e encaminhamento de decisões Themis | [Runbook](../runbooks/cloud360/THEMIS_GOVERNANCE.md) e [evidências](../evidence/cloud360/index.json) | Validar o perfil MCP local de leitura com evidências do Cloud 360 |
| 2026-12-01 | PR-11 · perfil MCP local de leitura | [Runbook](../runbooks/cloud360/MCP_LOCAL.md) e [evidências](../evidence/cloud360/index.json) | Fechar a demo Customer360 local em um comando, com consulta SQL e endpoint de insights |
| 2026-12-01 | PR-12 · demo Customer360 local | [Runbook](../runbooks/cloud360/CUSTOMER360.md) e [evidências](../evidence/cloud360/index.json) | Validar processamento incremental e reconciliação no Spark/Delta local |
| 2026-12-02 | PR-13 · CDC SQL local e pendências pré-cloud | [Checklist](../runbooks/cloud360/PRE_CLOUD.md) e [evidências](../evidence/cloud360/index.json) | Executar Spark/Delta e PostgreSQL reais em ambiente local e validar o runtime de observabilidade |
| 2026-12-02 | PR-14 · backup, restore e migração PostgreSQL local | [Checklist](../runbooks/cloud360/PRE_CLOUD.md#postgresql-local) e [evidências](../evidence/cloud360/index.json) | Validar a stack de observabilidade local |
| 2026-12-02 | Planejamento pré-cloud · revisão 1.0 | [Plano mestre](../../CLOUD360_PLANO_MESTRE.md), [roteiro Codex](../../CODEX_CONTINUIDADE_CLOUD360.md) e [índice](../evidence/cloud360/index.json) | Executar a prova de observabilidade local |
| 2026-12-02 | Histórico de execução · revisão 1.0 | [Entregas, commits, testes e limites de F0 a PR-14](../../CLOUD360_HISTORICO_EXECUCAO.md) e [índice](../evidence/cloud360/index.json) | Executar a prova de observabilidade local |
| 2026-12-03 | PR-15 · registro de plataforma, observabilidade, carga, AIOps, armazenamento e auditoria global (`e99b8b3`, `2ab9af7`) | [Runbook PR-15](../runbooks/cloud360/OBSERVABILITY_AIOPS.md), [runbooks SRE](../runbooks/cloud360/SRE_RUNBOOKS.md), [auditoria](../audit/INTEGRATION_AUDIT.md), [prontidão MCP](../audit/MCP_READINESS.md) e [índice](../evidence/cloud360/index.json) | UI do dashboard para plataforma/observabilidade/AIOps e traces OTLP no workload |
| 2026-12-03 | PR-16 · traces OTLP, métricas da Customer360 e do inbox Argus, telas do Command Center (`5ca49b5`, `19a9b5e`) | [Runbook PR-15](../runbooks/cloud360/OBSERVABILITY_AIOPS.md#traces) e [índice](../evidence/cloud360/index.json) chave `pr16` | PR-17 · Flyway e IaC PostgreSQL |
| 2026-12-03 | PR-17 · migrações Flyway e módulo Terraform PostgreSQL fail-closed (`7f94779`) | [Runbook DBRE/IaC](../runbooks/cloud360/DBRE_IAC.md) e [índice](../evidence/cloud360/index.json) chave `pr17` | Broker Redpanda → Argus → Spark/Delta → Customer360 |
| 2026-12-03 | PR-18 · stream integrado Redpanda → Argus → Spark/Delta → Customer360 (`2d4abbb`) | [Runbook stream](../runbooks/cloud360/STREAM_DELTA.md) e [índice](../evidence/cloud360/index.json) chave `pr18` | Lab A serverless no Floci |
| 2026-12-03 | PR-19 · Lab A serverless: núcleo de scoring em Lambda, Cloud Run e Azure Functions (`71dbf6d`) | [Runbook Lab A](../runbooks/cloud360/SERVERLESS_LAB_A.md) e [índice](../evidence/cloud360/index.json) chave `pr19` | Floci OCI, BI sobre o Gold, MLOps |
| 2026-12-03 | PR-20 · Floci OCI como quarto provedor (`f3f2302`) | [Runbook OCI](../runbooks/cloud360/OCI_FLOCI.md) e [índice](../evidence/cloud360/index.json) chaves `pr20`, `pr02.storage_runs`, `pr04.inventory_runs` | BI sobre o Gold, MLOps |
| 2026-12-03 | F13 · alertas de latência e saturação na prova E2E (`9a0bc9f`), 24/24 limpa | [Runbook observabilidade](../runbooks/cloud360/OBSERVABILITY_AIOPS.md) e [índice](../evidence/cloud360/index.json) chave `f13_latency_saturation_2026_12_03` | Contratos MCP F17 |
| 2026-12-03 | F17 · contratos MCP por provedor e checklist de autorização (`9bca93b`) | [MCP_CONNECTION_CONTRACTS](../audit/MCP_CONNECTION_CONTRACTS.md) | Sessão conjunta do gate MCP_CONNECTION_READY |
| 2026-12-03 | PR-21 · Lab E MLOps: registro assinado, gate, rollback e drift (`e25aac9`) | [Runbook Lab E](../runbooks/cloud360/MLOPS_LAB_E.md) e [índice](../evidence/cloud360/index.json) chave `pr21` | OmniMind/RAG com governança, multi-tenant |
| 2026-12-03 | PR-22 · balanceamento com HAProxy e telas de LB e MLOps (`d801d46`, `0692644`) | [Runbook balanceamento](../runbooks/cloud360/LOAD_BALANCER.md) e [índice](../evidence/cloud360/index.json) chave `pr22` | Multi-tenant F11, OmniMind/RAG |
| 2026-12-03 | PR-23 · multi-tenant com quotas por plano no balanceador (`fdcc498`) | [Runbook multi-tenant](../runbooks/cloud360/MULTI_TENANT.md) e [índice](../evidence/cloud360/index.json) chave `pr23` | OmniMind/RAG |
| 2026-12-03 | PR-24 · RAG governado sem LLM, índice por tenant e ferramentas MCP somente leitura (`1cff6ee`) | [Runbook RAG](../runbooks/cloud360/RAG_GOVERNED.md) e [índice](../evidence/cloud360/index.json) chave `pr24` | F15 Chaos |
| 2026-12-03 | PR-25 · chaos controlado e drill de backup/restore com RPO e RTO (`2f413d8`) | [Runbook chaos](../runbooks/cloud360/CHAOS_RECOVERY.md) e [índice](../evidence/cloud360/index.json) chave `pr25` | PR-26 FinOps |
| 2026-12-03 | PR-26 · FinOps com consumo medido e custo hipotético por arquitetura, tenant e inferência (`a921f67`) | [Runbook FinOps](../runbooks/cloud360/FINOPS.md) e [índice](../evidence/cloud360/index.json) chave `pr26` | F9 BI |
| 2026-12-03 | PR-27 · BI no Grafana sobre o Gold e as provas, leitor somente SELECT (`1d70801`) | [Runbook BI](../runbooks/cloud360/BI.md) e [índice](../evidence/cloud360/index.json) chave `pr27` | Matriz de mercado e vagas; gate MCP_CONNECTION_READY |
| 2026-12-03 | PR-28 · matriz de mercado e vagas, testes do CDC incremental (`339e92a`) | [Runbook](../runbooks/cloud360/MARKET_MATRIX.md), [matriz](../market/CLOUD360_MARKET_MATRIX.md) e [índice](../evidence/cloud360/index.json) chave `pr28` | Referências F1 com licenças; F8 Kubernetes se viável; gate MCP_CONNECTION_READY |
| 2026-12-03 | F1 · 86 referências do megaprompt com licença, consumidor e decisão de clone, nenhum clone (`298896d`) | [Referências](../integrations/CLOUD360_REFERENCES.md) e [índice](../evidence/cloud360/index.json) chave `f1_references` | F8 Kubernetes se viável; gate MCP_CONNECTION_READY |
| 2026-12-03 | PR-29 · Lab C em k3s (`d7c11bf`) e seções BI, Mercado e Kubernetes no dashboard (`3df6e28`) | [Runbook](../runbooks/cloud360/K8S_LAB.md) e [índice](../evidence/cloud360/index.json) chave `pr29` | CI do lab e Helm; SQS/DynamoDB no Floci; scan de imagens; topologia visual; ADWIN; gate |
| 2026-12-03 | PR-30 · CI com suíte e gates offline numa cópia limpa (`8465374`) | [Runbook](../runbooks/cloud360/CI.md) e [índice](../evidence/cloud360/index.json) chave `pr30` | SQS/DynamoDB no Floci; scan de imagens; topologia visual; ADWIN; gate |
| 2026-12-03 | PR-31 · SQS e DynamoDB no Floci AWS via boto3 (`acdc997`) | [Runbook](../runbooks/cloud360/AWS_DATA_PLANE.md) e [índice](../evidence/cloud360/index.json) chave `pr31` | Scan de imagens; topologia visual; ADWIN; gate |
| 2026-12-03 | PR-32 · scan offline das imagens, PR-33 · topologia visual e PR-34 · ADWIN (`3fca938`) | [Imagens](../runbooks/cloud360/IMAGE_SCAN.md), [ADWIN](../runbooks/cloud360/AIOPS_DRIFT.md), [dashboard](../runbooks/cloud360/DASHBOARD_LOCAL.md) e [índice](../evidence/cloud360/index.json) chaves `pr32`, `pr33` e `pr34` | Sessão conjunta do gate MCP_CONNECTION_READY |
| 2026-12-04 | Decisões do dono: imagens atualizadas e 13 provas de novo, todas PASS; Floci executando Lambda com o socket autorizado; clones só no pool do Jarvis; teste de conexão AWS somente leitura | [Imagens](../runbooks/cloud360/IMAGE_SCAN.md), [serverless](../runbooks/cloud360/SERVERLESS_LAB_A.md), [contratos MCP](../audit/MCP_CONNECTION_CONTRACTS.md) e [índice](../evidence/cloud360/index.json) chave `image_refresh_2026_12_04` | Sessão conjunta: `tools/aws_connection_check.py` com o perfil MFA de 1 h |
| 2026-12-08 | Kits de deploy AWS, Google Cloud e Azure; as três nuvens reais no ar ao mesmo tempo no dashboard, captura e destruição verificada (`cf1cc8e`, `c6e53b5`, `5e477db`) | [Kits](../runbooks/cloud360/CLOUD_DEPLOY_KITS.md) e [índice](../evidence/cloud360/index.json) chave `clouds_live_2026_12_08` | Vitrine Oracle |
| 2026-12-08 | Vitrine pública somente leitura na VPS Oracle Always Free: Compose isolado, Funnel HTTPS, Prometheus/Loki/Grafana existentes, seis classificações no painel, backup externo (`e39fe57`, `0563552`) | [Runbook](../runbooks/cloud360/ORACLE_SHOWCASE.md) e [índice](../evidence/cloud360/index.json) chave `oracle_showcase_2026_12_08` | Auditoria de capacidades e segurança; README final; renomear e push pelo dono |

O commit de contexto e auditoria é `73ce170`. O commit seguinte registra
a integração Jarvis e o índice de evidências F0. Os resultados classificados
como históricos e atuais ficam no índice para consulta entre sessões.
