# Status Cloud 360

| Entrega | Estado em 03/12/2026 |
| --- | --- |
| PR-00 · contexto e auditoria | Implementado localmente. Reconciliação com 11 correspondências e seis itens ausentes. |
| PR-01 · Jarvis | 11/11 referências clonadas e verificadas em workspace ignorado. Pool real do JARVIS localizado e ligado por referência (`JARVIS_POOL_LINKED_BY_REFERENCE`), sem clones novos. |
| PR-02 · baseline AWS + Floci Azure | S3 PASS · data plane local. Blob PASS · data plane local. E2E AWS amplo PASS · 13/13. |
| PR-03 · Floci GCP | GCS PASS. Pub/Sub PASS. Teardown verificado. |
| PR-04 · catálogo e inventário | Prévia v1 PASS, v2 bloqueado por fonte ausente. Inventário PASS nos três provedores e cinco tipos, com idempotência e teardown verificados. |
| PR-05 · leitura e dashboard | PASS em HTTP, navegador e layout móvel. Prévia histórica v1 identificada. Inventário mostra snapshots com o estado de encerramento. |
| PR-06 · primeira integração autoral | PASS para order.created → customer_activity.v1 → Pub/Sub → Argus Bronze. Reentrega, rejeição de schema e teardown verificados. |
| PR-07 · Silver e Gold | PASS para compras sintéticas, reconciliação, replay e rejeição de Bronze adulterado. |
| PR-08 · Gold no dashboard | PASS em API loopback, Parquet histórico e navegador desktop e móvel. A API esconde os valores quando a evidência está indisponível. |
| PR-09 · manifesto RiskCredit → Credit Score | PASS para contrato, hashes, proveniência e paridade em duas entradas sintéticas. Promoção SKIP com `PendingManualApproval`. |
| PR-10 · Themis | PASS para contrato, cinco cenários e cadeia de auditoria. O consumidor sintético recebeu apenas a decisão de permissão sem achados. |
| PR-11 · MCP local | PASS por stdio para catálogo, inventário histórico e evidências. O perfil anuncia quatro ferramentas de leitura. |
| PR-12 · demo Customer360 | PASS para replay do Bronze, reconciliação SQL do Gold e endpoint por cliente com uma página de demonstração. |
| PR-13 · CDC e pré-cloud | CDC e Gold PASS no DuckDB. Terraform e configuração Compose de observabilidade PASS em verificação estática. |
| PR-14 · PostgreSQL local | PASS em migração, rollback, benchmark e restore de 40.000 linhas com SHA-256 idêntico. |
| PR-15 · plataforma, observabilidade, carga e AIOps | Observabilidade + AIOps E2E PASS 18/18 em `2ab9af7` (MTTD 30,2 s, MTTR 105,5 s). Capacidade PASS 6/6 com k6. Avaliação AIOps em 40 cenários. Auditoria global `INTEGRATED_WITH_GAPS`: 26 módulos, 0 ligações quebradas, 26 lacunas. |
| PR-16 · traces, métricas de dados e telas | E2E 20/20 PASS em `19a9b5e` com traces no Jaeger e log → trace. Customer360 e inbox Argus com métricas. Dashboard com telas de plataforma, observabilidade, AIOps e armazenamento, 6/6 PASS em navegador desktop e celular. |
| PR-17 · Flyway e IaC PostgreSQL | DBRE 12/12 e IaC 14/14 PASS em `7f94779` (árvore limpa). Apply e destroy do módulo no Floci AWS; provider fail-closed. |
| PR-18 · stream integrado | 18/18 PASS em `2d4abbb`: Redpanda → inbox Argus → Bronze → Spark/Delta → Customer360, com queda de consumidor, ruído no stream e reconciliação com o PyArrow. |
| PR-19 · Lab A serverless | 19 PASS e 2 SKIP em `71dbf6d`: plano de controle Lambda no Floci, runtime oficial Lambda via RIE, contrato Cloud Run, paridade entre adaptadores. Em 04/12/2026, com o socket autorizado no perfil `floci-aws-lambda`, o Floci passou a executar a função: 20 PASS e 1 SKIP (host Azure Functions), resposta idêntica ao núcleo, sem contêiner sobrando. |
| PR-20 · Floci OCI | `f3f2302`: Object Storage, Queue com DLQ e inventário OCI verificados no emulador, sem socket do Docker. Catálogo com 6 serviços verificados. |
| PR-21 · Lab E MLOps | 26/26 em `e25aac9` (árvore limpa): registro assinado, recusas, gate, shadow, canary, rollback e drift PSI na família sintética `lab-scorecard`. |
| PR-22 · balanceamento | 15/15 em `0692644` (árvore limpa): HAProxy com 3 réplicas, sem recusas sob a carga que faz uma réplica sozinha recusar 30,7 %, failover sem erro, drenagem. Dashboard com seções de balanceamento e MLOps. |
| PR-23 · multi-tenant | 13/13 em `fdcc498` (árvore limpa): quotas 50/150/400 req/s cumpridas, vizinho barulhento contido (p95 da vítima 22,7 → 4,6 ms), medição por tenant. |
| PR-27 · BI | 12/12 em `1d70801` (árvore limpa): Grafana sobre o schema `bi` (Gold, rodadas, FinOps, quotas, chaos), leitor somente SELECT, totais reconciliados, recomendações em SQL. Gold com 1 grupo. |
| PR-28 · Matriz de mercado | 6/6 em `339e92a` (árvore limpa): 24/62 capacidades com prova local (D3), 49/62 documentadas, 27 citadas na amostra de 10 vagas (seleção, não censo). Pesquisa ampla de vagas pendente. |
| F1 · Referências | 86 registradas em `298896d`, 0 clonadas: 60 com licença permissiva, 6 AGPL (só a imagem publicada roda), 3 de terceiros sem licença (somente leitura), 9 repositórios próprios sem licença (decisão do dono), 1 URL não resolvida. |
| PR-29 · k3s | 19/19 em `d7c11bf` (árvore limpa): rolling update, rollout quebrado contido e desfeito, self-healing com 0 requisições falhas, drift reconciliado, HPA 3 → 6. Matriz atualizada: 27/62 com prova. UI com BI, Mercado e Kubernetes (`eb3128f24e36`). |
| PR-30 · CI | PASS em `8465374` (árvore limpa): 199 testes numa cópia limpa do commit, referências, auditoria e compose OK; matriz SKIP sem a semente. Workflow pronto, ainda sem execução no GitHub (depende de push). Matriz: 28/62 com prova. |
| PR-31 · SQS e DynamoDB | 18/18 em `acdc997` (árvore limpa): DLQ, lote, long polling, FIFO com dedup; GSI, condicional, lock otimista e transação tudo-ou-nada, pelo boto3 com perfil nulo e guarda de loopback. Matriz: 30/62 com prova. |
| PR-32 · scan de imagens | 21/21 em `3fca938` (árvore limpa): 17 imagens fixadas analisadas offline pelo Trivy, sem rede e sem socket; 46 críticas (44 com correção), 10 candidatas a versão nova, Grafana e Jaeger em Alpine fora de suporte. Pins preservados. |
| PR-33 · topologia visual | UI `50cd336cdc6d` em `3fca938` (árvore limpa): grafo SVG dos 44 módulos por nível de dependência e estado, seção de imagens, desktop e celular sem erro. |
| PR-34 · ADWIN | 5/5 em `3fca938` (árvore limpa): ADWIN em stdlib; drift sintético com 100 % de detecção, 0 falso alarme e atraso médio de 35 pontos (Page-Hinkley: 17 pontos, com 2,1 falsos alarmes por 1.000); MTTD nos incidentes de 107 s (Page-Hinkley: 148 s). |
| Sequência local | Concluída. O gate MCP_CONNECTION_READY aguarda a sessão conjunta. |
| PR-26 · FinOps | 14/14 em `a921f67` (árvore limpa): consumo medido e precificado com ratecard hipotético; right-sizing de US$ 108 para US$ 18/mês; Lambda mais barato só abaixo de 33,6 req/s; custo cobrado zero. |
| PR-25 · chaos e restore | 24/24 em `2f413d8` (árvore limpa): banco pausado sem perda de escrita confirmada, OOM contido, restore com RTO de cerca de 10 s e RPO de 12,3 s (um backup) contra 2,2 s (backup a cada 2 s). |
| PR-24 · RAG governado | 19/19 em `1cff6ee` e de novo em `2f413d8` (árvore limpa): BM25 e híbrido 9/9, denso OmniMind 7/9 sem resposta errada, fronteira de tenant, quarentena, PII e auditoria. Sem LLM. Regressão de 08/12 corrigida: indexação em janelas, 19/19 em \80e1df36b2c9\ (denso 8/9 respondidas, 0 erradas, abstém em 1; híbrido 9/9). Estudo em [RAG_RETRIEVAL_STUDY](../audit/RAG_RETRIEVAL_STUDY.md). |
| F13 · latência e saturação | E2E 24/24 em `9bca93b` (árvore limpa): alertas de erro, latência e saturação disparam, são entregues e resolvem. |
| F17 · contratos MCP | Contratos por provedor e checklist de autorização em [MCP_CONNECTION_CONTRACTS](../audit/MCP_CONNECTION_CONTRACTS.md). |
| Atualização das imagens (04/12/2026) | 10 imagens trocadas por decisão do dono; 13 provas rodaram de novo, todas PASS (chave `image_refresh_2026_12_04`). Scan: críticas 46 → 7, altas 1.040 → 434, nenhuma imagem com o sistema base fora de suporte. Clones de referência só no pool do Jarvis. |
| Nuvens reais (08/12/2026) | AWS Lambda + HTTP API, Cloud Run privado e Azure Functions no ar ao mesmo tempo, PASS 12/12, 15/15 e 13/13; destruídas com verificação. Hoje estão **desligadas após validação** (chave `clouds_live_2026_12_08`). |
| Vitrine Oracle (08/12/2026) | **No ar**, permanente, somente leitura, em ARM64 Always Free. Verificação pública PASS 26/26 e backup externo PASS 4/4 (chave `oracle_showcase_2026_12_08`, [runbook](../runbooks/cloud360/ORACLE_SHOWCASE.md)). |
| Reauditoria (08/12/2026) | 24 provas locais reexecutadas: 23/24 PASS. O RAG só vetorial (backend de comparação) regrediu com o corpus maior; o caminho governado híbrido segue 100 %. AIOps somente leitura sobre a VPS real: observação PASS, simulado de queda PASS (Prometheus 41,9 s, AIOps 43,1 s, alerta real 330 s). Floci: 12 serviços com plano de dados, 5 com plano de controle, 2 sem suporte. Catálogo: 77/232 serviços com prova. Segurança: 0 segredos em arquivos e histórico. [Auditoria](../audit/CAPABILITY_AUDIT.md). |
| Integração (REAUDITORIA §7) | 47 módulos, 0 ligações quebradas, 1 lacuna aberta (evidência de `ecosystem_repos`), 24 justificadas com motivo em [INTEGRATION_AUDIT](../audit/INTEGRATION_AUDIT.md). Baseline 99d199b: 26 lacunas sem motivo. |
| Segurança e recuperação (REAUDITORIA §8) | Restore da vitrine fora da VPS 16/16 (`oracle_restore_2026_12_08`). SBOM de 17 imagens, licenças e endurecimento por serviço em [SUPPLY_CHAIN](../audit/SUPPLY_CHAIN.md) (PASS_WITH_FINDINGS). Varredura de segredos com limites declarados, 0 achados. Coolify e GCP: proposta e procedimento, aguardando autorização. |
| Estabilidade (REAUDITORIA §9) | Lock exclusivo do projeto Compose (`tools/lab.py`), herdado pelo reproof_all; matriz regenerada antes da prova; túnel do AIOps em 29090; Loki com espera de ingestão; operações que exigem socket do Docker classificadas na hora como NEEDS_DOCKER. |
| Painel (REAUDITORIA §10) | Estudo do RAG, cadeia de suprimentos e restore lidos de artefato conferido. Visão técnica em [CLOUD360_VISAO_TECNICA](../CLOUD360_VISAO_TECNICA.md). |
| Fechamento da REAUDITORIA (08/12/2026) | **PASS_WITH_FINDINGS.** Rodada completa 28/30. `aws_deploy_floci` e `observability` falharam com o host disputado e passaram sozinhas, 13/13 e 24/24: 30/30. 354 testes OK, 342 artefatos íntegros, 161/232 serviços com prova, 0 regressões, 0 segredos. Comparativo com a baseline 99d199b em [REAUDITORIA_COMPARATIVO](../audit/REAUDITORIA_COMPARATIVO.md) (chave `reaudit_final_2026_12_08`). |
| Credit Risk Lifecycle Lab (08/12/2026) | **PASS_WITH_FINDINGS** em três execuções (`6609166e8b33`, `fdaee06d6deb`, `59706b2b1a91`). RiskCredit: métricas reproduzidas (\|Δ\| < 1e-6), paridade golden 25/25, `PendingManualApproval`/HIGH preservado e recusado pelo registry. Família sintética: serving por contrato, labels com maturidade, drift, SHAP, EL/Vasicek, aprovação segregada, revisão vencida, rollback. E12 PARTIAL (latência em processo). Pendências do dono em [OWNER_DECISIONS](../labs/credit_risk/OWNER_DECISIONS.md). |
| Azure & Databricks Engineering Lab (09/12/2026) | **PASS** local 16/16 em escala completa (run `ec029137d55d`; o run `80480db06d4b` com FAIL por colisão de `customer_id` no gerador ficou preservado e foi corrigido com teste). Spark 3.5.3 + Delta 3.2.1 em contêiner `--network none`. Notebooks 01–10 PASS (`e0643fcbd509`). Guia de estudo e gabarito em [de_lab](../labs/de_lab/README.md). |
| Sessão Azure real do DE Lab (09/12/2026) | **PASS, REAL_AZURE, DESTROYED_VERIFIED.** Free Trial com spending limit On, `eastus`. Databricks premium com Unity Catalog: job 5/5 (CDC MERGE, DataFrame = SQL em 63.177 linhas, DELETE → RESTORE com RTO 135 s, GRANT). ADF real disparou o job via Managed Identity: Succeeded em 559,7 s. Ambiente destruído, assinatura com 0 recursos. Custo estimado ≈ US$ 0,33 dentro do crédito; lançamento pendente no Cost Management. Chave `azure_real_2026_12_09`; diário em [AZURE_REAL_SESSION](../labs/de_lab/AZURE_REAL_SESSION.md). Vitrine Oracle republicada 26/26 (`oracle_showcase_2026_12_09`). Testes: cloud360 437 OK, tools 10 OK; integração sem lacunas abertas (25 justificadas); capability audit PASS_WITH_FINDINGS, 352 artefatos íntegros, 0 segredos. |
| Gate MCP_CONNECTION_READY | Pré-requisitos locais prontos; teste de conexão AWS somente leitura (`tools/aws_connection_check.py`) pronto para a sessão conjunta. Estado por fase em [prontidão MCP](../audit/MCP_READINESS.md). |
| Próximas fatias | Sequência local concluída. O que resta é a sessão conjunta do gate e as decisões do dono, listadas em [prontidão MCP](../audit/MCP_READINESS.md#próxima-sequência-sugerida). |

Passaram 91 testes automatizados (82 em `cloud360/tests` e 9 em `tools/tests`). O replay confirmou 1
compra e 1990 unidades mínimas. HTTP validou a página,
a consulta por cliente, o escopo por tenant e a rejeição de escrita.
O desembolso em nuvem real foi R$ 0.

Os hashes e a proveniência ficam no [índice de evidências](../evidence/cloud360/index.json).
O [histórico de execução](../../CLOUD360_HISTORICO_EXECUCAO.md) reúne as etapas
concluídas, provas e pendências registradas de F0 a PR-15.
