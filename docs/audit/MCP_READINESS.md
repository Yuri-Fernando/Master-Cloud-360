# Prontidão para o gate MCP_CONNECTION_READY

**Data** 2026-12-03 · **Branch** `feat/cloud360-pr15-platform-core` · **Gate** NÃO ATINGIDO · sequência local concluída, aguardando a sessão conjunta

O megaprompt manda parar em MCP_CONNECTION_READY depois das fases F0–F17.
Este documento compara cada fase com o que existe e foi provado. As categorias
seguem a regra de honestidade de estado: `IMPLEMENTADO + TESTADO` só com teste
ou prova no índice de evidências; `PARCIAL` quando parte do escopo foi feita;
`PENDENTE` quando nada executável existe.

## Situação em 09/12/2026

Os pré-requisitos do gate ficaram prontos, e o MCP real já tinha sido testado na conta AWS em 12/11/2026 (perfil
somente leitura com MFA: AWS MCP Server com 8 ferramentas e `eks-mcp-server` com 16; ver [mcp/README](../../mcp/README.md)).
Depois disso, as sessões reais de AWS, Google Cloud e Azure foram usadas e destruídas com verificação, e o projeto GCP do
laboratório foi excluído em 09/12/2026. Na nuvem restam só a vitrine Oracle e o backup externo dela. A sessão conjunta
multicloud deixou de ter objeto: não há conta com recurso ativo para ler. Próximos passos: reconectar o perfil somente
leitura só quando uma sessão real for reaberta, estender o contrato a Azure e Google Cloud, e, na v0.6, um perfil de
escrita com aprovação humana por operação.

## Fases

| Fase | Estado | O que existe | O que falta |
| --- | --- | --- | --- |
| F0 · Contexto e auditoria | IMPLEMENTADO + TESTADO | Ingestão da raiz por SHA-256, baseline AWS, megaprompt e adendo revisados (`ROOT_CONTEXT_CHANGELOG`) | — |
| F1 · Repositórios e dependências | PARCIAL | Pool real do JARVIS localizado (212 repos), `storage_manager` com plano de clone shallow/partial/sparse, overflow `Q:/Cloud360/references` | Duplicatas consolidadas em 04/12/2026: clones só no pool do Jarvis. Falta escolher a licença dos repositórios próprios sem licença (decisão do dono). As 86 referências do megaprompt estão registradas com licença, consumidor e decisão de clone, e nenhum clone foi feito |
| F2 · Floci e sandboxes | IMPLEMENTADO + TESTADO | AWS 2.4.0, Azure 0.17.0, GCP 0.13.0 e OCI 0.8.0 com teardown verificado; perfis no lab | Serviços OCI baseados em container (exigem o socket do Docker) |
| F3 · Catálogo e matriz de mercado | PARCIAL | Catálogo v1 (prévia histórica), extensões C360-001..013, matriz de mercado com amostra de 10 vagas, níveis D0/D1/D3 e próximas implementações (PR-28, 6/6) | Catálogo v2 (fonte ausente), pesquisa ampla de vagas nas 18 famílias do plano |
| F4 · SDKs, APIs e adaptadores | PARCIAL | S3, Blob, GCS, Pub/Sub por SDK oficial; SQS com DLQ, FIFO e long polling e DynamoDB com GSI, condicional, lock otimista e transação no Floci AWS (PR-31, 18/18) | SNS, EventBridge, Kinesis |
| F5 · Inventário e topologia | IMPLEMENTADO + TESTADO | Inventário dos 3 provedores com snapshots e diff; topologia de módulos em `/api/v1/platform/topology` | Topologia de recursos cloud (hoje é de módulos) |
| F6 · Serverless e aplicações | PARCIAL | Plano de controle Lambda no Floci, execução no runtime oficial Lambda (RIE), contrato Cloud Run e forma Azure Functions com saída idêntica (PR-19) | Host Azure Functions, API Gateway. A invocação pelo Floci foi liberada em 04/12/2026 com o perfil `floci-aws-lambda` |
| F7 · Data Engineering e bancos | PARCIAL | RetentIQ → Pub/Sub → Argus Bronze/Silver/Gold, CDC DuckDB, PostgreSQL local, Flyway com prova de upgrade/checksum/falha atômica/restore (PR-17), stream Redpanda → Argus → Spark/Delta → Customer360 com reconciliação (PR-18) | Orquestração (Airflow), CDC do PostgreSQL para o stream |
| F8 · DevOps e Kubernetes | PARCIAL | Compose com perfis, imagens fixadas, módulo Terraform PostgreSQL fail-closed com plan/apply/destroy no Floci e Trivy (PR-17); Lab C em k3s com Pod Security restricted, rolling update e rollout quebrado desfeito sem requisição falha, self-healing, drift declarativo e HPA (PR-29, 19/19); CI com suíte e gates offline numa cópia limpa do commit, mesmo ponto de entrada no GitHub Actions (PR-30) | Helm, controlador GitOps de pull (Argo CD/Flux), primeira execução do workflow no GitHub (depende de push) |
| F9 · BI | PARCIAL | Schema `bi` carregado só de evidência verificada, dashboard Grafana com 8 painéis e recomendações em SQL, leitor somente SELECT, totais reconciliados com o Parquet (PR-27, 12/12) | Gold maior (persistir o do stream), camada semântica (dbt), analytics embarcado com RBAC |
| F10 · MLOps e LLMOps | PARCIAL | Manifesto RiskCredit → Credit Score com paridade, governança Themis; Lab E com registro assinado, gate, shadow, canary, rollback e drift PSI (PR-21, 26/26); RAG governado sem LLM com índice por tenant, citação por frase, quarentena de injeção, PII redigido e auditoria (PR-24, 19/19) | MLflow, serving HTTP monitorado pelo registro, geração por LLM e avaliação de LLMOps |
| F11 · Clientes e produção | PARCIAL | Tenants fixos no workload com métricas por tenant; quotas por plano no balanceador, vizinho barulhento e medição por tenant (PR-23, 13/13) | Identidade autenticada por tenant, arquitetura AWS de produção documentada |
| F12 · Carga e capacidade | IMPLEMENTADO + TESTADO | HAProxy com 3 réplicas, failover e drenagem (PR-22, 15/15); `loadgen` (7 perfis), k6, `capacity_proof` com joelho, capacidade por réplica e Little por etapa | Soak longo; réplicas em máquinas separadas |
| F13 · SRE e observabilidade | IMPLEMENTADO + TESTADO | SLI/SLO, burn-rate, Prometheus, Alertmanager, Loki, Jaeger com traces da aplicação e log → trace, Grafana como código, prova E2E 24/24 com alertas de erro, latência e saturação | Nenhuma no lab local |
| F14 · AIOps e self-healing | PARCIAL | 8 detectores, 4 forecasts, RCA, remediação governada com auditoria, avaliação em 40 cenários, laço fechado provado; assistente RAG consulta as ferramentas MCP somente leitura por papel e tenant, e pedidos de ação vão para revisão humana (PR-24); ADWIN em stdlib contra Page-Hinkley em drift sintético, com 100 % de detecção e 0 falso alarme (PR-34, 5/5) | Diagnóstico por LLM local, mais ações tipadas |
| F15 · Chaos, segurança e FinOps | PARCIAL | Injeção de falha limitada, scan de segredos, Themis, relatório de armazenamento; executor de chaos com raio de impacto, perda de dependência, OOM contido e drill de restore com RPO e RTO (PR-25, 24/24); FinOps com consumo medido, ratecard hipotético, right-sizing, rateio por tenant e ponto de equilíbrio, custo cobrado 0 (PR-26, 14/14); scan offline de vulnerabilidades das 17 imagens fixadas, com 46 críticas registradas e recomendações de versão (PR-32) | Restore point-in-time, Chaos Mesh, políticas como código (OPA/Kyverno), troca das versões fixadas recomendadas (com prova de cada lab) |
| F16 · Dashboard master | PARCIAL | Telas de catálogo, inventário, Gold, plataforma, observabilidade, AIOps, balanceamento, multi-tenant, MLOps, RAG, chaos, FinOps, BI, mercado, Kubernetes, topologia visual em SVG, imagens e armazenamento, provadas em navegador desktop e celular (UI `50cd336cdc6d`, PR-33) | Inventário de recursos por provedor em tempo real (depende das contas reais, na sessão conjunta) |
| F17 · Preparação MCP | IMPLEMENTADO (documental) | Servidor MCP local stdio somente leitura com 6 ferramentas e testes; [contratos por provedor e checklist de autorização](MCP_CONNECTION_CONTRACTS.md) | Nenhuma no repositório: o restante é a sessão conjunta |
| F18 · Gate | AGUARDANDO SESSÃO CONJUNTA | Pré-requisitos locais prontos | Checklist de autorização com o dono, um provedor por vez |

## Integração global (adendo obrigatório)

`tools/integration_audit.py` cruza o registro de módulos com código, testes,
rotas, ferramentas MCP, evidências, catálogo e métricas. Resultado atual:
`INTEGRATED_WITH_GAPS`. São 44 módulos, sem ligações quebradas, sem código órfão
e com 27 lacunas listadas em [INTEGRATION_AUDIT.md](INTEGRATION_AUDIT.md).
Constantes duplicadas a consolidar: `PROVIDERS` (sandbox, catalog, dashboard),
`LOCAL_SOCKETS` (sandbox, lab) e `MAX_BODY` (workload, alert_receiver).

## O que continua proibido até a sessão conjunta

Instalar ou ativar MCPs, conectar contas cloud reais, usar a AWS configurada,
consumir créditos, criar trials, executar Terraform/SDK/CLI contra endpoints reais.

## Próxima sequência sugerida

A sequência local, de custo zero, foi concluída até o PR-34. Tudo o que resta
é decisão do dono ou depende de conta real:

1. Sessão conjunta do gate: checklist de
   [MCP_CONNECTION_CONTRACTS](MCP_CONNECTION_CONTRACTS.md), um provedor por
   vez, a começar pelo perfil somente leitura.
   O primeiro passo é o teste de conexão somente leitura com a AWS
   (`tools/aws_connection_check.py`), feito junto com o dono.
2. Decisões do dono:
   - escolher a licença dos repositórios próprios sem licença;
   - a VPS Oracle Always Free para o dashboard fica para o fim (decisão de
     04/12/2026);
   - o push e a troca de nome do repositório ficam com o dono, no fim.
   Já resolvidas em 04/12/2026: socket do Docker para o Floci (F6),
   consolidação do pool (F1) e atualização das imagens do lab.
3. Sem decisão pendente, mas fora do escopo local de agora:
   - Helm e GitOps de pull (F8);
   - Airflow (F7);
   - restore point-in-time (F15);
   - diagnóstico por LLM local (F14);
   - pesquisa ampla de vagas (F3);
   - primeira execução do CI no GitHub, que depende de push pelo @devops.
