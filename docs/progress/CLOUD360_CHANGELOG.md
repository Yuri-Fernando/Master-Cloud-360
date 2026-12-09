# Changelog Cloud 360

## Desenvolvimento após AWS-Project v0.4.0 · 2026-11-23

- **F0 / PR-00 · 73ce170** · Ingestão stdlib da raiz e inboxes com SHA-256, metadados,
  histórico de revisões, reconhecimento por hash e inspeção de ZIP. Auditoria AWS
  e reconciliação do handoff, com execução de testes estáticos e unitários.
- **F0 / PR-01** · Workspace Jarvis local, registro persistente dos clones
  públicos e dos checkouts autorais existentes, fluxo de sync em dry-run por
  padrão e auditoria de pin e licença.
- A sequência de commits locais pode ser recuperada com
  `git log --oneline v0.4.0..HEAD`. A versão publicada de referência
  permanece v0.4.0.

## PR-02 · 2026-11-24 · Perfis locais de storage

- `be25409` adicionou o runner de storage, perfis Floci AWS/Azure e cinco testes.
- `d7c7cf1` adotou bridge dedicada após o Docker descartar as vinculações em
  rede interna. Os runs interrompidos e as verificações de limpeza foram preservados.
- `cdc85a0` passou a consultar a versão do servidor Docker no preflight após
  timeouts intermitentes de `docker info`.
- S3 PASS · data plane local. Azure Blob PASS · data plane local.
  Revalidação ampla da baseline AWS PASS · 13/13.
- Organização da raiz com 14 realocações verificadas por hash, índice geral de
  documentação e runbook com comandos de reprodução.
- Próxima etapa. PR-03 · validar GCS e Pub/Sub no Floci GCP.

## PR-03 · 2026-11-24 · Perfil GCP

- `d88c159` introduziu o perfil GCP, os SDKs e os testes de limpeza.
- `4eed35a` passou a usar `/_floci-gcp/health` após o diagnóstico
  confirmar 404 na rota genérica. O download mantém o endereço do run.
- `9ebec85` usa os transportes do pacote `google.pubsub_v1` em
  `google-cloud-pubsub 2.31.1`. A tentativa anterior aprovou GCS e
  chegou à importação de Pub/Sub, onde falhou antes do primeiro RPC.
- GCS PASS via SDK REST. Pub/Sub PASS via SDK gRPC, com
  confirmação de entrega, ACK e exclusão dos recursos próprios no fluxo de sucesso.
- Passaram 17 testes unitários, a configuração dos três perfis no Compose
  e o `pip check` no ambiente Python 3.10 isolado.
- A varredura inicial da raiz encontrou zero itens pendentes. Os resultados,
  digests, tempos, hashes e tentativas ficam no índice de evidências.
- PR-04 · preparar catálogo e inventário com evidências verificadas.

## PR-04 · 2026-11-24 · Catálogo e inventário

- Implementei a prévia e o validador canônico, com limites de tamanho, SHA
  de origem e checagem de grupos e IDs. O v2 permanece ausente e o import
  encerra com código 2.
- A prévia tem 232 serviços, 62 capacidades e evidência local específica
  de quatro serviços e 38 operações.
- O inventário por SDK captura snapshots, diff, estabilidade de repetição e
  erro `STALE` sem perder o último snapshot. Resultado PASS nos três provedores e cinco tipos, com idempotência e teardown verificados.
- Passaram 22 testes unitários. Consulte os hashes, o commit executado e
  todas as tentativas no [índice de evidências](../evidence/cloud360/index.json).
- PR-05 · preparar a leitura do catálogo e do inventário para o dashboard, com v2 pendente.

## PR-05 · 2026-11-24 · Dashboard local de leitura

- `de6d524` entrega a tela e quatro endpoints versionados para proveniência,
  serviços, capacidades e inventário histórico.
- `dfaaf04` mantém os detalhes de evidência legíveis no celular. A prova em
  390 px passou sem rolagem lateral na página ou na tabela.
- Busca, filtros, paginação e evidências foram validados no navegador.
  O painel exibe a origem v1, a carga v2 pendente e o encerramento dos runs.
- Passaram 28 testes, a checagem de sintaxe JS e dez verificações HTTP
  e de navegador. Capturas e hashes no [índice](../evidence/cloud360/index.json).
- A próxima etapa é a primeira integração autoral.

## PR-06 · 2026-11-24 · Atividade de cliente

- e92fc57 conecta o barramento InMemoryBus do RetentIQ e o gravador Bronze
  do Argus por meio de um tópico e uma assinatura Floci Pub/Sub de uso local.
- O contrato customer_activity.v1 mantém a forma anterior. A descrição
  referencia a prova local desta fase.
- O NACK provocou reentrega do mesmo evento. A chave por tenant e evento
  preservou uma linha, e uma versão desconhecida foi registrada em quarentena.
- Passaram 33 testes automatizados e 39 verificações do run. Veja
  as origens, os hashes e o teardown no [índice](../evidence/cloud360/index.json).

## PR-07 · 2026-11-25 · Silver e Gold

- ae309cb reconcilia o Parquet Bronze com o SQLite e o digest do evento.
- Silver tipa identidade, tempo UTC e valor em unidade mínima. Gold
  agrega compras e clientes únicos por tenant e dia UTC.
- Passaram 36 testes automatizados, duas execuções com Parquets idênticos
  e a rejeição de uma cópia adulterada do Bronze.
- A próxima etapa é expor o Gold no dashboard de dados.

## PR-08 · 2026-11-25 · Compras Gold no dashboard

- `cccd739` adicionou a consulta Gold de leitura em loopback e a seção RetentIQ
  com resumo, tabela por tenant/dia UTC e detalhes de proveniência.
- A consulta conferiu os hashes do relatório e do Parquet e reconciliou as
  quantidades e os valores. Os montantes viajam como inteiros em texto na API.
- PASS em 32 testes Cloud 360, nove testes de contexto, verificação de sintaxe
  JavaScript e prova local em Microsoft Edge desktop e móvel. R$ 0 em nuvem real.
- Próxima etapa. Validar localmente o contrato de manifesto RiskCredit → Credit Score.

## PR-09 · 2026-11-30 · Manifesto RiskCredit → Credit Score

- `f6f4c29` adicionou a prova offline de `model_manifest.v1` com o
  publicador existente e armazenamento em memória.
- PASS para os hashes do pacote, seis arquivos compartilhados, referência
  Git de origem e paridade de duas entradas sintéticas com o scorer fixado.
- A primeira execução do scorer ficou FAIL porque o modo isolado do
  Python ocultou `python-dateutil`. `ed9b599` usou os pacotes locais
  e a reexecução passou.
- PASS em 37 testes Cloud 360 e nove testes de ferramentas. Publicação S3
  e promoção ficaram SKIP nesta etapa. O model card segue pendente de
  aprovação manual. R$ 0 em nuvem real.
- Próxima etapa. Validar a decisão de governança do Themis em uma integração local antes de iniciar MCP.

## PR-10 · 2026-11-30 · Decisões de governança Themis

- `277f0f1` adicionou o contrato `governance_decision.v1`, o
  encaminhamento local e a prova com o detector, motor e logger fixados.
- A primeira prova rejeitou os hashes exportados por `git archive`, que
  converteu as quebras de linha. `274aabe` passou a ler os blobs
  diretamente e a reexecução confirmou os bytes do pin.
- PASS em cinco cenários sintéticos e 51 testes automatizados. O consumidor
  recebeu uma decisão. A cadeia de auditoria rejeitou uma cópia alterada.
- A leitura inicial do G: retornou arquivos vazios e bloqueou o preflight.
  Na retomada, a leitura, os pins e a varredura de contexto passaram.
- OmniMind, LLM e MCP ficaram fora da prova. R$ 0 em nuvem real.
- Próxima etapa. Validar o perfil MCP local de leitura com evidências do Cloud 360.

## PR-11 · 2026-12-01 · Perfil MCP local de leitura

- `0ebc305` adicionou o perfil stdio para consulta de catálogo,
  inventário histórico e resumo das evidências.
- PASS em 46 testes Cloud 360, nove testes de ferramentas e nove verificações
  da prova do protocolo. A sessão também passou com o MCP Python SDK 2.2.0.
  R$ 0 em nuvem real.
- Próxima etapa. Fechar a demo Customer360 local em um comando, com consulta SQL e endpoint de insights.

## PR-12 · 2026-12-01 · Demo Customer360 local

- `3da7d29` adicionou replay do Bronze, reconciliação com SQLite,
  página local e endpoint de insights por cliente.
- PASS em 49 testes Cloud 360, nove testes de ferramentas e sete
  verificações da prova local. O Edge passou em desktop e em 390 px.
  R$ 0 em nuvem real.
- Próxima etapa. Validar processamento incremental e reconciliação no Spark/Delta local.

## PR-13 · 2026-12-01 a 2026-12-02 · CDC SQL e pré-cloud

- `45e296c` provou carga inicial, mudanças incrementais, replay, tombstone,
  evento atrasado e rollback atômico no DuckDB.
- PASS em 58 testes das suítes e sete verificações da prova incremental.
  Terraform e configuração Compose de observabilidade passaram em verificações
  estáticas. Spark/Delta, PostgreSQL e observabilidade em execução seguem pendentes.
- O [checklist pré-cloud](../runbooks/cloud360/PRE_CLOUD.md) registra os marcos
  remanescentes. Desembolso em nuvem real de R$ 0.

## PR-14 · 2026-12-02 · PostgreSQL local

- `2fd41ee` adicionou uma prova em cluster temporário com socket Unix.
- PASS em migração SQL e rollback do índice, captura de EXPLAIN e
  backup/restore de 40.000 linhas com SHA-256 idêntico.
- O primeiro initdb em /tmp falhou ao ler arquivos gerados. A prova
  passou em /dev/shm.
- Spark 3.5.3 e Delta 3.2.1 passaram em carga, merge, replay, tombstone
  e paridade dos hashes do Gold. Desembolso em nuvem real de R$ 0.

## Planejamento pré-cloud 1.0 · 2026-12-02

- Adiciona na raiz o [plano mestre](../../CLOUD360_PLANO_MESTRE.md) com
  estado acumulado, backlog, critérios de aceite, dependências e a etapa
  final para AWS, Azure e GCP.
- Adiciona o [roteiro de retomada do Codex](../../CODEX_CONTINUIDADE_CLOUD360.md)
  com preflight, comandos locais comprovados e forma de registrar evidências.
- Vincula os novos documentos aos registros de execução e ao índice de
  evidências. O próximo trabalho é a observabilidade local. O orçamento
  em nuvem real continua em R$ 0.

## Histórico de execução 1.0 · 2026-12-02

- Adiciona o [histórico de execução na raiz](../../CLOUD360_HISTORICO_EXECUCAO.md)
  com entregas, commits, testes, falhas, correções e limites de F0 a PR-14,
  além da consolidação do planejamento pré-cloud.
- Vincula cada etapa aos runbooks e ao índice de evidências. A validação desta
  revisão cobre a documentação. A próxima prova é a observabilidade local
  em execução. O desembolso em nuvem real foi de R$ 0.

## PR-15 · 2026-12-03 · Plataforma integrada, observabilidade, carga e AIOps

- `e99b8b3` adicionou telemetria stdlib com labels limitados, o workload de
  inferência sintético, o gerador de carga, o motor AIOps (detecção, forecast,
  RCA, remediação governada), o laboratório Compose por perfis, a prova E2E de
  observabilidade, o registro de 26 módulos em 19 camadas, as rotas de
  plataforma no dashboard, duas ferramentas MCP-ready, o gerenciador de
  armazenamento e a auditoria global de integração.
- A primeira prova E2E falhou: a regra de SLI ficava vazia sem séries 5xx, e
  o diretório de auditoria não existia. Corrigido com `or 0 * sum(...)` e criação do diretório.
- `2ab9af7` mediu a capacidade com keep-alive HTTP/1.1, backlog 128 e
  `perf_counter`, e trocou a verificação de Little pela forma N = X·(R+Z) por
  etapa. Foram oito rodadas de capacidade, quatro delas FAIL; as causas estão no índice.
- Observabilidade + AIOps PASS 18/18 em `2ab9af7`. Capacidade PASS 6/6, com o
  joelho em 20 VUs para o bulkhead 16. O k6 passou nos thresholds.
- Runbooks SRE (4 com alerta, 10 como procedimento), relatório de prontidão
  MCP por fase F0–F18 e auditoria `INTEGRATED_WITH_GAPS` com 0 ligações quebradas.
- 91 testes passaram. Desembolso em nuvem real: R$ 0. Gate MCP não atingido.
- Próxima etapa: UI do dashboard para os novos dados e traces OTLP no workload.

## PR-16 · 2026-12-03 · Traces, métricas da Customer360 e telas do Command Center

- `5ca49b5` adicionou tracing stdlib com W3C `traceparent`, allowlist de
  atributos e exportação OTLP/HTTP JSON em segundo plano para o Jaeger do lab.
  Traces com erro são sempre retidos. O workload grava `trace_id` no log, e o
  Grafana liga o log do Loki ao trace no Jaeger.
- A Customer360 ganhou `/metrics` com rota em template, latência de consulta,
  resultado de lookup e linhas por estágio do medallion. O inbox do Argus conta
  resultados por motivo de quarentena.
- `19a9b5e` adicionou ao dashboard as telas de plataforma, observabilidade,
  AIOps e armazenamento, com prova em Chromium headless (desktop e celular).
  A primeira rodada falhou por rolagem horizontal de 303 px no celular,
  corrigida com quebra de linha na navegação.
- E2E 20/20 PASS em `19a9b5e`: 50 traces de predição encadeados, 0 spans
  descartados, log de erro → trace com span de erro. Navegador 6/6 PASS.
- Auditoria: 27 módulos, 0 ligações quebradas, 24 lacunas (eram 26).

## PR-17 · 2026-12-03 · Migrações Flyway e IaC PostgreSQL fail-closed

- `7f94779` adicionou o perfil `dbre` (PostgreSQL 16 em tmpfs, sem porta no host)
  e o Flyway 10.10.0 com migrações V1–V3 e um caso negativo V4 fora da location.
- Prova DBRE 12/12 PASS: upgrade com 40.000 linhas preservadas, troca de plano
  pelo índice novo, checksum de script editado, falha atômica do V4,
  dump/restore com histórico e rebuild com o mesmo schema.
- Módulo Terraform PostgreSQL/RDS com provider que só aceita endpoint loopback
  e credenciais falsas. Prova IaC 14/14 PASS: guardas de variável, Trivy sem
  achado HIGH/CRITICAL, plan, apply e destroy no Floci AWS 2.4.0.
- Trivy dos arquivos do lab sem achados (fecha o SKIP do PR-15).
- Auditoria: 28 módulos, 0 ligações quebradas, 24 lacunas.

## PR-18 · 2026-12-03 · Stream Redpanda → Argus → Spark/Delta → Customer360

- `2d4abbb` adicionou a prova integrada do caminho de dados: dois lotes
  sintéticos no Redpanda, inbox do Argus com commit do offset depois da
  gravação, Bronze pelas funções fixadas do Argus, Silver/Gold em Delta na
  imagem `argus-spark-delta:3.5` sem rede, e Customer360 servindo o Silver Delta.
- Negativos: consumidor que cai sem commit, republicações, conflito de
  identidade, schema desconhecido, JSON inválido, mensagem grande, regras do
  Silver (não compra, 3 casas decimais, sem pedido) e coluna extra no Delta.
- 18/18 PASS em árvore limpa. Gold e Silver Delta iguais ao medallion PyArrow.
- `Inbox.ingest_many` grava um lote por transação antes do offset.
- Correção: o módulo `iac_postgres` apontava para CLOUD-001 (Object Storage no
  catálogo); passou a CLOUD-006 (IaC) e CLOUD-015 (PostgreSQL).
- Auditoria: 29 módulos, 0 ligações quebradas, 25 lacunas.

## PR-19 · 2026-12-03 · Lab A serverless

- `71dbf6d` extraiu o scorecard para `cloud360/serverless/scoring_core.py`
  (stdlib) e criou adaptadores Lambda, Cloud Run e Azure Functions.
- Plano de controle Lambda no Floci AWS: versões, alias, rollback e
  concorrência reservada. Execução do mesmo pacote no runtime oficial Lambda
  python3.11 (RIE) e no contrato Cloud Run com SIGTERM gracioso.
- Saída idêntica nos quatro caminhos. Containers read-only, sem
  capabilities, só em loopback e sem o socket do Docker.
- 19 PASS e 2 SKIP. A invocação pelo Floci fica `BLOCKED_BY_AUTHORIZATION`:
  exigiria montar o socket do Docker no emulador.
- Auditoria: 30 módulos, 0 ligações quebradas.

## PR-20 · 2026-12-03 · Floci OCI como quarto provedor

- `f3f2302` adicionou `floci/floci-oci:0.8.0` ao sandbox e ao lab, só em
  loopback, sem socket do Docker e com os serviços baseados em container em
  modo mock.
- Object Storage OCI no fluxo comum de storage e inventário. Fila OCI com
  visibilidade, delete sem reentrega e DLQ após duas entregas.
- Catálogo com `oci.object-storage` e `oci.queue` verificados (6 serviços no
  total). Dashboard e MCP passam a mostrar o inventário OCI.
- Rodadas em árvore limpa: storage + queue com 32 verificações e inventário,
  ambas `DATA_PLANE_VERIFIED_LOCAL`. Suíte: 120 testes OK.

## 2026-12-03 · Constantes duplicadas e prova MCP

- `3758ce8` eliminou as quatro constantes duplicadas apontadas pela auditoria
  (`PROVIDERS`, `LOCAL_SOCKETS`, `MAX_BODY`, `LOOPBACK`). Onde o significado era
  o mesmo, ficou uma definição importada; onde era diferente, o nome mudou.
- A prova do MCP local esperava 4 ferramentas desde o PR-15. Foi atualizada
  para as 6 e para o inventário OCI e passou em árvore limpa.

## 2026-12-03 · Alertas de latência e saturação e contratos MCP (F13, F17)

- `9a0bc9f` levou a prova E2E de observabilidade a 24 verificações: latência
  injetada com rajada de carga dispara `Cloud360LatencyP95High` e
  `Cloud360Saturation`, que chegam ao Alertmanager e resolvem após a limpeza.
  Rodada limpa `cloud360-pr15-obs-8c009836c284`: 24/24. Suíte: 120 testes OK.
- `9bca93b` adicionou os contratos de conexão MCP por provedor e o checklist da
  sessão conjunta ([MCP_CONNECTION_CONTRACTS](../audit/MCP_CONNECTION_CONTRACTS.md)).
  Nada foi instalado, ativado ou conectado.

## PR-21 · 2026-12-03 · Lab E MLOps

- `e25aac9` adicionou o registro local da família sintética `lab-scorecard`:
  manifestos assinados com Ed25519, sete motivos de recusa, gate por AUC,
  Brier e latência, shadow, canary determinístico, drill de rollback, drift
  por PSI (só recomendação) e auditoria encadeada por hash.
- Interface: `/api/v1/mlops/registry` e `cloud360_platform` com `section=mlops`.
  Registro de plataforma com 32 módulos, sem ligações quebradas.
- Rodada limpa `cloud360-pr21-mlops-8a05b0e5076a`: 26/26. Suíte: 128 testes OK.
  O RiskCredit real segue fora do escopo, com `PendingManualApproval`.

## PR-22 · 2026-12-03 · Balanceamento com HAProxy e telas no dashboard

- `d801d46` adicionou o perfil `loadbalancer` (HAProxy 3.0.32 endurecido, só no
  loopback) na frente de três réplicas do workload, a prova com k6, a API
  `/api/v1/loadbalancer`, a seção `loadbalancer` do `cloud360_platform`, o job
  Prometheus do HAProxy e as seções Balanceamento e MLOps do dashboard.
- `c3d716f` e `0692644` deixaram resilientes o reinício da réplica, o teardown
  e a verificação de retorno.
- Rodada limpa `cloud360-pr22-lb-182043bb12cf`: 15/15. Com 30 VUs, a réplica
  sozinha recusou 30,7 %, e com o balanceador nada foi recusado. A queda foi
  detectada em 1,98 s, sem nenhuma falha. Dashboard 6/6 em desktop e celular
  (`cloud360-pr16-ui-28bd74edfcf3`). Suíte: 133 testes OK.

## PR-23 · 2026-12-03 · Multi-tenant com quotas por plano

- `fdcc498` adicionou o front end `tenants` ao HAProxy: recusa tenant
  desconhecido e aplica quotas de 50, 150 e 400 req/s, contadas sobre as
  requisições admitidas. Inclui a prova `tenant_proof`, a API
  `/api/v1/tenants`, a seção `tenants` do `cloud360_platform` e a seção
  Multi-tenant do dashboard.
- Rodada limpa `cloud360-pr23-tenants-4c0eba19c309`: 13/13. Cada plano foi
  contido na própria quota. Com outro tenant inundando o sistema, o p95 da
  vítima foi de 2,5 ms para 22,7 ms sem quota e de volta a 4,6 ms com quota.
  LB 15/15 e dashboard 6/6 na mesma árvore. Suíte: 135 testes OK.

## PR-24 · 2026-12-03 · RAG governado, sem LLM

- `1cff6ee` adicionou `rag_governed` e a prova `rag_proof`. O assistente usa um
  índice por tenant sobre os runbooks e as fixtures sintéticas, e cada frase da
  resposta é extraída de uma fonte, com citação. Usa os guardrails e o
  retriever do OmniMind e o detector de PII do Themis, nos commits fixados.
  Pedidos de ação e PII vão para a revisão humana, as ferramentas MCP somente
  leitura são autorizadas por papel e tenant, e a auditoria é encadeada. Inclui
  a API `/api/v1/rag`, a seção `rag` do `cloud360_platform`, o módulo
  `governed_rag` e a seção RAG do dashboard.
- Rodada limpa `cloud360-pr24-rag-acef15144bab`: 19/19. BM25 e híbrido (RRF)
  acertaram 9/9. O retriever denso do OmniMind acertou 7/9, se absteve nas
  outras 2 e não deu nenhuma resposta errada. Não houve vazamento entre tenants.
  Dashboard 6/6 (`cloud360-pr16-ui-366b4be258cb`). Suíte: 145 testes OK.
- `92d448c` tirou o runbook do RAG do corpus. Ele descreve as perguntas de
  avaliação e, indexado, respondia à pergunta de fronteira a partir da
  descrição do teste. Rodada limpa `cloud360-pr24-rag-b7dba73356bd`: 19/19.
- `3e23a99` passou a marcar a árvore como suja também quando o corpus em
  `docs/` mudou. Rodada limpa `cloud360-pr24-rag-71d58e0104a8`: 19/19, com o
  corpus de 96 trechos de 23 fontes (o runbook de chaos entrou) e os mesmos
  resultados por backend.

## PR-25 · 2026-12-03 · Chaos controlado e drill de backup/restore

- `2f413d8` adicionou o executor `chaos.run`, o perfil `chaos` e a prova
  `chaos_proof`. O executor verifica o estado estável, impõe prazo, sempre
  faz rollback, confirma a recuperação e só aceita alvos do lab. O perfil
  tem um probe de escrita e um alocador limitado a 48 MiB. Inclui a API
  `/api/v1/chaos`, a seção `chaos` do `cloud360_platform`, o módulo
  `chaos_lab` e a seção Chaos do dashboard.
- Rodada limpa `cloud360-pr25-chaos-8f306518ed72`: 24/24.
  - Banco pausado: o cliente voltou 0,013 s depois do unpause, sem perder
    nenhuma escrita confirmada.
  - OOM: contido no contêiner, que parou depois de dois reinícios.
  - Restore com um backup: RTO 10,4 s e RPO 12,3 s.
  - Restore com backup a cada 2 s: RTO 9,2 s e RPO 2,2 s.
  - Backup truncado: recusado.
  - Dashboard 6/6 (`cloud360-pr16-ui-e7aba00d38c5`). Suíte: 155 testes OK.

## PR-26 · 2026-12-03 · FinOps com consumo medido e custo hipotético

- `a921f67` adicionou o ratecard manual (preços públicos de lista de Lambda e
  Fargate, com fonte e data, rotulados como hipotéticos), o modelo
  `cloud360/finops.py` e a prova `finops_proof`. Inclui a API
  `/api/v1/finops`, a seção `finops` do `cloud360_platform`, o módulo
  `finops_lab` e a seção FinOps do dashboard.
- Rodada limpa `cloud360-pr26-finops-3ab1b0bb2b66`: 14/14.
  - Medido: 360 req/s com 0,20 núcleo de CPU.
  - Tamanho padrão do Fargate: US$ 108,12/mês hipotéticos, com 6,7 % da CPU usada.
  - Fargate com right-sizing: US$ 18,02/mês.
  - Lambda: US$ 193,21/mês, mais barato só abaixo de 33,6 req/s.
  - Custo cobrado: zero em todas as linhas.
  - Dashboard 6/6 (`cloud360-pr16-ui-7e0f735504c9`). Suíte: 162 testes OK.

## PR-27 · 2026-12-03 · BI sobre o Gold e as provas

- `1d70801` adicionou `cloud360/bi.py`, o datasource `cloud360-bi`, o
  dashboard Grafana `cloud360-bi` e a prova `bi_proof`.
  - O datasource se conecta como `bi_reader`, que só tem SELECT.
  - O dashboard tem 8 painéis SQL.
  - Inclui a API `/api/v1/bi`, a seção `bi` do `cloud360_platform` e o módulo
    `bi_lab`.
- Rodada limpa `cloud360-pr27-bi-eeac98499fa0`: 12/12.
  - Painéis consultados pela API do Grafana.
  - Totais reconciliados com o Parquet.
  - O leitor não consegue escrever.
  - As recomendações de custo, arquitetura, recuperação e receita são geradas
    em SQL.
  - O Gold indexado tem um único grupo.
  - Suíte: 169 testes OK.
- Regressão da observabilidade com o datasource novo: `cloud360-pr15-obs-62e974ccecff`, 24/24 em `1d70801`.

## PR-28 · 2026-12-03 · Matriz de mercado e vagas

- `339e92a` adicionou `tools/market_matrix.py`, a amostra de vagas, o
  dicionário de termos e a matriz em `docs/market/`.
  - A matriz cruza a semente de 62 capacidades (SHA fixado) com 10 vagas do
    adendo e com os módulos que têm prova.
  - Inclui a API `/api/v1/market`, a seção `market` do `cloud360_platform` e o
    módulo `market_matrix`.
- Rodada limpa `cloud360-pr28-market-c89f8e91a648`: 6/6.
  - Níveis: 24 em D3, 25 em D1 e 13 em D0.
  - 27 capacidades citadas na amostra, 14 delas com prova.
  - A primeira da lista de próximas é SQL analytics serverless (CLOUD-017).
- Testes unitários do CDC incremental (`incremental_sql`, que não tinha teste)
  e vínculo do `load_balancer_lab` a CLOUD-034.
- Suíte: 182 testes OK.
- Auditoria: 39 módulos, 0 quebrados, 27 lacunas.

## F1 · 2026-12-03 · Referências do megaprompt

- `298896d` adicionou `tools/references.py`, `ecosystem/references.json` e
  `docs/integrations/CLOUD360_REFERENCES.md`.
- 86 repositórios registrados: 13 próprios e 73 de terceiros.
  - Cada um traz licença, classe, módulos consumidores, presença no pool e
    decisão de clone.
  - O lab usa 12 por imagem ou pacote fixado, e 9 já estão no pool.
  - Nenhum clone foi feito.
- Licenças que o GitHub não classifica foram lidas à mão: Metabase, MCP
  servers, FOCUS, loghub e Argus.
- `onnx/onnxruntime` e `river-ml/river` são URLs do megaprompt que não existem.
- Suíte: 189 testes OK.
- Auditoria: 39 módulos, 0 quebrados, 26 lacunas.

## PR-29 · 2026-12-03 · Lab C em k3s

- `d7c11bf` adicionou o perfil `k8s` (k3s v1.33.1), os manifestos em
  `cloud360/labs/k8s` e a prova `k8s_proof`.
  - Inclui a API `/api/v1/k8s`, a seção `k8s` do `cloud360_platform` e o
    módulo `k8s_lab`.
  - O workload ganhou `--bind 0.0.0.0`, só para o pod.
- Rodada limpa `cloud360-pr29-k8s-3ac25949030b`: 19/19.
  - Rolling update com 1.047 requisições e 0 falhas.
  - Rollout quebrado contido por readiness e desfeito, com 1.681 requisições
    e 0 falhas.
  - Pod substituído em 10,7 s.
  - Drift detectado e reconciliado.
  - HPA de 3 para 6 em 35 s.
- Rodada da matriz `cloud360-pr28-market-03e94a9199f5`: 27/62 capacidades com
  prova, após o k3s.
- `3df6e28` adicionou as seções BI, Mercado e Kubernetes ao dashboard. Rodada
  de UI `cloud360-pr16-ui-eb3128f24e36`: 6/6.
- Suíte: 195 testes OK.
- Auditoria: 40 módulos, 0 quebrados, 26 lacunas.

## PR-30 · 2026-12-03 · CI

- `8465374` adicionou `tools/ci.py`, `.github/workflows/cloud360-ci.yml` e
  `cloud360/requirements-ci.txt`.
  - Inclui a API `/api/v1/ci`, a seção `ci` e o módulo `ci_pipeline`
    (CLOUD-035).
- Rodada limpa `cloud360-pr30-ci-62e9e91f08b3`: PASS.
  - 199 testes numa cópia `git archive`, sem dados privados.
- Rodada da matriz `cloud360-pr28-market-33e0e97fd037`: 28/62 capacidades
  com prova.

## PR-31 · 2026-12-03 · SQS e DynamoDB no Floci AWS

- `acdc997` adicionou `cloud360/aws_data_proof.py` e
  `cloud360/tests/test_aws_data.py` (4 testes sem Docker).
  - Inclui a API `/api/v1/aws/data`, a seção `aws_data` e o módulo
    `provider_aws_data` (CLOUD-013, CLOUD-016, CLOUD-029).
- Rodada limpa `cloud360-pr31-awsdata-c0c0b264a441`: 18/18.
- Rodada da matriz `cloud360-pr28-market-8e3f3ed25c37`: 30/62 capacidades
  com prova.
- Suíte: 203 testes. Auditoria: 42 módulos, 0 quebrados, 26 lacunas.

## PR-32, PR-33 e PR-34 · 2026-12-03 · imagens, topologia e ADWIN

- `3fca938` adicionou:
  - `cloud360/image_scan.py`, com a API `/api/v1/security/images`, a seção
    MCP `images` e o módulo `image_scan` (CLOUD-012, CLOUD-037);
  - o ADWIN em `cloud360/aiops/detectors.py` e `cloud360/aiops/drift_proof.py`,
    com a API `/api/v1/aiops/drift`, a seção `drift` de `cloud360_aiops` e o
    módulo `aiops_drift`;
  - as seções Topologia e Imagens no dashboard.
- Rodada limpa do scan `cloud360-pr32-imagescan-d16929473862`: 17 imagens, 46 críticas (44 com correção).
- Rodada limpa do drift `cloud360-pr34-drift-aa2caccd1293`: 5/5.
- Rodada de UI `cloud360-pr16-ui-50cd336cdc6d`: 6/6, indexada em `pr33`.
- Rodada da matriz `cloud360-pr28-market-ed178999f33c`: 30/62 capacidades
  com prova.
- Suíte: 209 testes. Auditoria: 44 módulos, 0 quebrados, 27 lacunas.
- O gate `requirements_cover_imports` do CI pegou o `boto3`/`botocore` do PR-31
  sem versão fixada. `52183da` fixou o par compatível 1.40.61. O Python local
  tem o botocore 1.43.108, fora da faixa que o boto3 declara. O
  `pip install --dry-run` resolveu o par sem conflito, e a rodada
  `cloud360-pr30-ci-3b3a39819726` passou: 209 testes numa cópia limpa.

## Decisões do dono e atualização das imagens · 2026-12-04

- `889e41e`: versões novas das 10 imagens candidatas do scan (Prometheus
  v3.5.5, Alertmanager v0.35.1, Loki 3.7.11, Promtail 3.6.11, Jaeger 1.76.0,
  Grafana 12.4.16, Redpanda v25.3.18, Postgres 16.16-alpine3.24, k6 1.8.3 e
  k3s v1.34.13 por digest). Também o perfil `floci-aws-lambda`, o único com o
  socket do Docker, e os clones de referência só no pool do Jarvis.
- Serverless com `--floci-socket`: `cloud360-pr19-serverless-861351b22d05`,
  20 PASS e 1 SKIP em árvore limpa. O Floci executou a função em 24,2 s, com
  resposta idêntica ao núcleo.
- Provas que rodaram de novo com as imagens novas, todas PASS: observabilidade
  24/24, capacidade 6/6, BI 12/12, stream 18/18, Flyway 12/12, chaos 24/24,
  MLOps 26/26, k3s 19/19, balanceador 15/15, tenant 13/13 e FinOps 14/14.
- Quatro rodadas falharam e foram repetidas, e as falhas ficaram registradas
  no índice. A observabilidade falhou porque o Grafana 12 derrubou a conexão
  durante a migração inicial; a prova agora espera o `/api/health`. Balanceador,
  tenant e FinOps estouraram o prazo do Docker ou do workload com a máquina
  sob carga, e passaram ao rodar sozinhos.
- Scan `cloud360-pr32-imagescan-8fb6f5976bac`: 21/21; críticas 46 → 7, altas
  1.040 → 434, nenhuma imagem com o sistema base fora de suporte. O Jaeger
  1.76.0 concentra 4 críticas, e o Jaeger 2 fica como passo próprio.
- `tools/aws_connection_check.py` e seus 4 testes: teste de conexão AWS
  somente leitura para a sessão conjunta. Sem a flag
  `--i-authorize-real-aws`, nada sai da máquina.
- Decisões: VPS Oracle só no fim; push e troca de nome do repositório com o
  dono, no fim.
- CI `cloud360-pr30-ci-766313a5d375` em `3a91f7f`: PASS numa cópia limpa; `market_matrix` como SKIP porque a fonte privada de capacidades não entra na cópia.

## REAUDITORIA §3-16 · 2026-12-08

- `36af71d`: catálogo v2 canônico com 232 serviços, varredura Floci multicloud e nível de prova por serviço (161/232).
- `3a5bed9`: o workload passou a ler o corpo pequeno que ficava sem leitura antes de responder.
- `4f52573`: estudo experimental do AIOps (`aiops_study_2026_12_08`) e regra da VPS com piso de efeito.
- `01a14db`: o RAG só vetorial passou a indexar em janelas (`windows_norm`), e a regressão pr24 foi resolvida
  (`80e1df36b2c9`).
- `95098b3` e `c4d946b`:
  - lacunas de integração justificadas uma a uma (1 aberta, 24 `JUSTIFIED`);
  - registros `UNKNOWN` resolvidos pela própria evidência.
- `54df1df`:
  - restore da vitrine fora da VPS;
  - SBOM, licenças e endurecimento por serviço;
  - lock do laboratório;
  - 5 novas etapas no `reproof_all`;
  - painel consolidado.
- Fechamento:
  - rodada completa `76b5459eaea7`: 28/30;
  - `aws_deploy_floci` e `observability` passaram sozinhas (`bd57d7a0b55c`, `226e4560a900`);
  - auditoria `efee1e6eb316`: PASS_WITH_FINDINGS;
  - o texto de limites da varredura de segredos deixou de citar prefixos literais;
  - [comparativo com a baseline](../audit/REAUDITORIA_COMPARATIVO.md), chave `reaudit_final_2026_12_08`.

## Credit Risk Lifecycle Lab · 2026-12-08

- `cfe6fbc`: prova local de pins (`tools/repo_pins.py`), entrada `ifrs17`, marcador `owner_reuse`.
- `5347e48`: pacote `cloud360/credit_risk` (métricas, adaptador RiskCredit nos pins, SHAP, sintético, monitoramento,
  financeiro, governança, serving), quatro contratos `credit_*`, `credit_risk_proof`, módulo `credit_risk_lab`,
  rota `/api/v1/credit-risk`, seção MCP e seção Crédito no dashboard.
- Prova: execuções `6609166e8b33`, `fdaee06d6deb`, `59706b2b1a91`, todas PASS_WITH_FINDINGS (E00/E08/E09 com achados, E12 PARTIAL), 10/10 verificações
  na última; rede bloqueada; manifestos de modelo validados.
- Estudo: guia com 34 perguntas, 14 exercícios conferidos por código, SQL point-in-time, roteiro de demo,
  notebooks 01–10 executados (`py -3.10 -B -m cloud360.credit_risk.notebooks --execute`), errata privada fora do Git.
- Testes: cloud360 405 OK, tools 10 OK; auditoria de integração 0 lacunas abertas; capability audit PASS_WITH_FINDINGS
  (falhas históricas `aws_deploy_floci` e `observability` da rodada anterior).

## Azure & Databricks Engineering Lab · 2026-12-09

- `9d5acb2` → `0c14840`: medallion Spark/Delta local, jobs de filtro, APIs, formatos, performance, recuperação Delta,
  streaming, ADF local, Workflow em bundle, UC por código, NoSQL, Git DR e ponte Gold para o Credit Risk Lab.
- `b9b82b1`, `bc14944`, `856782a`: auditoria P0 do RiskCredit com patch local não aplicado no upstream; serving isolado.
- `93a15bb`: prova integrada `de_lab_proof_2026_12_09` (FAIL preservado, depois PASS 16/16) e ferramentas Azure somente leitura.
- `151033d`, `bc17911`: sessão Azure real (Databricks + UC + ADF) PASS, export, backup e destruição verificada (0 recursos);
  rota `/api/v1/de-lab`, seção MCP `de_lab` e bloco no dashboard.
- `274aa69`: vitrine Oracle republicada, 26/26.
- Estudo: fichas F1–F14 com números reais, 10 exercícios com gabarito separado, 30 perguntas de seguimento, demo de 8 minutos,
  glossário e notebooks 01–10 executados.
