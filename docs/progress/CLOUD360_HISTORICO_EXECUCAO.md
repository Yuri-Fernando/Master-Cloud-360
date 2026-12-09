# Histórico de execução do Cloud 360

**Revisão 1.0** · 02/12/2026

**Recorte** · Da auditoria F0 ao PR-14 e à consolidação documental do plano
pré-cloud em `4a93cc5`.

Este histórico reúne o que foi implementado e o que foi efetivamente
testado no AWS-Project. Consulte o plano mestre
para o trabalho futuro e o roteiro Codex
para retomar a execução.

[Arquivo mestre de execução](CLOUD360_MASTER.md) ·
[Changelog](CLOUD360_CHANGELOG.md) ·
[Decisões](CLOUD360_DECISION_LOG.md) ·
[Índice de evidências](../evidence/cloud360/index.json)

O desembolso registrado nas etapas Cloud 360 abaixo foi **R$ 0 em nuvem
real**. O índice conserva o escopo de cada execução, seus pins e hashes.
Os relatórios completos, capturas, logs e anexos privados permanecem no
workspace local. As contagens de testes pertencem à respectiva etapa.

## F0 · 23/11/2026

### PR-00 · Auditoria da baseline e ingestão de contexto

- Identifiquei a baseline AWS v0.4.0 em `f26489b` e conferi o submódulo
  Enterprise no pin `508dbac`. Inventariei o código, contratos, ferramentas,
  infraestrutura e trilhas históricas com distinção entre prova emulada e
  execução real anterior.
- Conciliei as referências do handoff usando SHA-256, versões e inspeção
  de ZIP como dados. O registro da comparação aponta 11 correspondências
  e seis itens ausentes. Registrei as duplicatas e divergências.
- Implementei `tools/context_ingest.py` para varredura, diff, relatório e
  reconhecimento por hash. O histórico de revisão fica no registro privado.
  Terraform, Compose, Kustomize e os contratos passaram nas verificações
  estáticas descritas na baseline. Docker Linux ficou indisponível para a
  execução ampla nova nesta etapa.
- A baseline lista separadamente as provas AWS e Floci que já existiam.
  [Baseline](../audit/BASELINE_AS_BUILT.md) ·
  [Conflitos e decisões de contexto](../context/CONFLICTS_AND_DECISIONS.md)

**Commit** `73ce170`.

### PR-01 · Registro local do Jarvis

- Criei o workspace local privado, registrei referências públicas,
  checkouts autorais, pins e licenças. As 11 referências foram clonadas e
  verificadas. O sync tem dry-run como padrão.
- Registrei a divergência observada no checkout Credit Score. A integração
  com a instalação privada do Jarvis ficou em
  `PENDING_PRIVATE_JARVIS_INTEGRATION`. Os clones e o registro completo
  ficaram em área ignorada pelo Git.
  [Runbook Jarvis](../integrations/JARVIS_WORKSPACE.md)

**Commit** `30824c6`.

## Floci, SDKs, catálogo e dashboard · 24/11/2026

### PR-02 · AWS e Azure locais

- Implementei perfis e runner para S3 e Azure Blob, com SDKs, fixture
  sintético, portas efêmeras e verificação de criação, listagem, escrita,
  leitura, SHA-256 e remoção dos recursos criados pelo teste.
- A primeira estratégia de rede interna perdeu as vinculações de porta.
  Corrigi para bridge dedicada. Ajustei o preflight após timeouts
  intermitentes de `docker info`. As tentativas interrompidas e a
  verificação de limpeza estão no índice.
- S3 e Blob passaram. A reexecução ampla AWS/Floci passou **13/13**.
  Organizei a raiz com 14 realocações verificadas por hash, índice de
  documentação e comandos de reprodução.
  [Runbook S3 e Blob](../runbooks/cloud360/STORAGE_FLOCI.md) ·
  [Matriz Floci](../audit/FLOCI_SERVICE_MATRIX.md)

**Commits** `be25409`, `d7c7cf1`, `cdc85a0` e `59b44e4`.

### PR-03 · GCP local

- Adicionei o perfil Floci GCP, dependências SDK e testes de teardown.
  Storage passou via REST. Pub/Sub passou via gRPC com criação do tópico e
  da assinatura, publicação, leitura, ACK e limpeza.
- A rota genérica de saúde retornou 404. Ajustei para
  `/_floci-gcp/health` e preservei o endpoint do run nos downloads.
  Corrigi também a importação dos transportes do Pub/Sub após uma tentativa
  que passou GCS e falhou antes do primeiro RPC.
- Passaram **17 testes unitários**, a configuração dos três perfis Compose e
  `pip check` em Python 3.10. [Runbook GCP](../runbooks/cloud360/GCP_FLOCI.md)

**Commits** `d88c159`, `4eed35a`, `9ebec85` e `60ce63c`.

### PR-04 · Catálogo e inventário verificáveis

- Implementei a prévia v1 e o importador/validador canônico. A prévia tem
  232 serviços e 62 capacidades. Quatro serviços e 38 operações receberam
  evidência local específica nessa etapa.
- O inventário por SDK gera snapshots e diff, conserva a última leitura
  válida em falhas e marca `STALE`. Passou em três provedores e cinco tipos
  de recurso, com idempotência e teardown verificados.
- Passaram **22 testes unitários**. A fonte v2 ficou ausente, com retorno 2
  no import correspondente. A prévia histórica permaneceu disponível.
  [Runbook catálogo e inventário](../runbooks/cloud360/CATALOG_INVENTORY.md)

**Commits** `e118a5b` e `75e0bc7`.

### PR-05 · Dashboard e API de leitura

- Entreguei o painel e quatro endpoints locais para proveniência, serviços,
  capacidades e inventário histórico. A interface mostra a origem do
  catálogo, a carga v2 pendente e a situação de encerramento dos runs.
- Validei pesquisa, filtros, paginação e consulta de evidências em
  navegador. Ajustei a legibilidade dos detalhes no layout móvel e
  confirmei a tela de 390 px sem rolagem lateral.
- Passaram **28 testes**, a checagem de sintaxe JavaScript e dez verificações
  HTTP e de navegador. As capturas têm hashes no índice.
  [Runbook do dashboard](../runbooks/cloud360/DASHBOARD_LOCAL.md)

**Commits** `de6d524`, `dfaaf04` e `99ec951`.

## Integrações autorais e consumo de dados · 24 a 30/11/2026

### PR-06 · RetentIQ → Pub/Sub → Argus Bronze

- Conectei a emissão `order.created` pelo InMemoryBus do RetentIQ, a
  conversão no contrato `customer_activity.v1`, a entrega via Floci Pub/Sub
  e a escrita Bronze do Argus em Parquet.
- Provei reentrega após NACK, ACK após registro no diário SQLite,
  deduplicação por tenant e evento, quarentena de schema desconhecido e
  leitura de retorno do Bronze. O teardown verificou a remoção dos recursos
  do run.
- Passaram **33 testes automatizados e 39 verificações do run**.
  [Runbook de atividade](../runbooks/cloud360/CUSTOMER_ACTIVITY.md)

**Commits** `e92fc57` e `5b5cad9`.

### PR-07 · Silver e Gold

- Implementei a promoção do Bronze após conferir o hash do Parquet, o
  diário SQLite e o digest do evento. Silver tipa identidade, data UTC e
  valor em unidade mínima. Gold agrega compras, clientes únicos e valor
  por tenant e dia UTC.
- Passaram **36 testes**. Duas execuções geraram Parquets idênticos byte a
  byte. A prova rejeitou um Bronze adulterado. A investigação da lentidão
  no G: identificou espera na leitura de metadados, e as duas execuções
  finais passaram no checkout de origem.
  [Runbook Silver e Gold](../runbooks/cloud360/ACTIVITY_MEDALLION.md)

**Commits** `ae309cb` e `dc8826a`.

### PR-08 · Gold no dashboard

- Adicionei a rota `GET /api/v1/data/activity/gold` e a visualização de
  compras por tenant e dia UTC. A leitura confere relatório, hash do
  Parquet, origem Bronze e reconciliação antes de entregar os totais.
- Testei a indisponibilidade do artefato e a ocultação dos valores em caso
  inválido. A prova mostrou uma compra, um cliente único e 1.990 unidades
  mínimas. Passaram **41 testes**, a checagem JavaScript e a prova Edge em
  desktop e 390 px. Os montantes são transmitidos como inteiros em texto.
  [Gold no dashboard](../runbooks/cloud360/DASHBOARD_LOCAL.md#gold-retentiq)

**Commits** `cccd739` e `01b2570`.

### PR-09 · RiskCredit → Credit Score

- Implementei a prova offline do `model_manifest.v1` com publicador e
  armazenamento em memória. Conferi oito objetos do manifesto, os seis
  arquivos compartilhados e a correspondência com o commit de origem
  registrado pelo Credit Score.
- A primeira execução da inferência falhou porque o isolamento ocultou o
  `python-dateutil`. Corrigi o subprocesso e repeti a prova nos pins.
  Duas entradas sintéticas produziram paridade com diferença máxima 0.
- Passaram **46 testes**. O card ficou em `PendingManualApproval`.
  Publicação S3, promoção, assinatura e execução da Lambda têm provas
  próprias pendentes.
  [Runbook do manifesto](../runbooks/cloud360/MODEL_MANIFEST.md)

**Commits** `f6f4c29`, `ed9b599` e `9433b4d`.

### PR-10 · Decisões de governança do Themis

- Implementei o contrato `governance_decision.v1` e a ponte que registra a
  decisão antes de encaminhar permissões sem achados ao consumidor.
- O preflight inicial falhou por leituras vazias no G:. Após a recuperação,
  confirmei os cinco blobs fixados. A primeira prova rejeitou a conversão
  de quebras de linha pelo `git archive`. Corrigi para leitura direta dos
  blobs e repeti a validação.
- Passaram **51 testes**. Dos cinco cenários sintéticos, um foi encaminhado.
  A auditoria recusou uma cópia adulterada e o e-mail sintético ficou fora
  do log. OmniMind e LLM ficaram fora da prova com consumidor sintético.
  [Runbook Themis](../runbooks/cloud360/THEMIS_GOVERNANCE.md)

**Commits** `277f0f1`, `274aabe` e `b69bc8c`.

## MCP local, Customer360 e provas de dados · 01 e 02/12/2026

### PR-11 · Perfil MCP local de leitura

- Entreguei o perfil stdio com quatro ferramentas para visão geral,
  catálogo, inventário e evidências locais. As projeções devolvem
  contagens, estados e hashes com os identificadores e caminhos privados preservados no workspace.
- Validei o ciclo de vida do protocolo, inventários históricos AWS/Azure/GCP,
  rejeição de método, ferramenta e argumento fora da interface e uma
  sessão com o SDK Python MCP 2.2.0. Passaram **55 testes**, além de nove
  verificações de protocolo.
  [Runbook MCP local](../runbooks/cloud360/MCP_LOCAL.md)

**Commits** `0ebc305` e `5b5c6ed`.

### PR-12 · Demo Customer360 em um comando

- Criei uma demo que lê o Bronze verificado, recalcula Silver e Gold e
  confere os agregados num snapshot SQLite temporário. O
  `GET /customer/{id}/insights?tenant_id={tenant}` consulta o cliente por
  tenant, e a página local exibe as métricas e o link JSON.
- Passaram **58 testes**, sete verificações HTTP e a prova em Edge desktop e
  390 px. Validei respostas 400, 404 e 405, escopo de tenant e uma compra de
  19,90 na unidade do evento. A demo usa replay do Bronze indexado.
  [Runbook Customer360](../runbooks/cloud360/CUSTOMER360.md)

**Commits** `3da7d29` e `60a5181`.

### PR-13 · Referência incremental no DuckDB

- Implementei carga inicial, atualização, inserção, replay, tombstone,
  evento atrasado e rollback atômico por conflito. Comparei os agregados do
  Gold e guardei os hashes por fase para uso como referência.
- Passaram **58 testes** e sete verificações incrementais. Terraform passou
  em formatação e o Compose de observabilidade passou em validação da
  configuração. O Docker Linux estava indisponível para a próxima prova de
  runtime.
- Revisei o `chat.md` por SHA-256 como contexto privado. O arquivo permaneceu
  fora dos commits. [Referência incremental](../runbooks/cloud360/PRE_CLOUD.md#referência-incremental) ·
  [Histórico de contexto](../context/ROOT_CONTEXT_CHANGELOG.md)

**Commits** `45e296c` e `d9c1df5`.

### PR-14 · PostgreSQL e Spark/Delta locais

- Preparei PostgreSQL 16.15 isolado no Ubuntu WSL com socket Unix
  temporário. A primeira inicialização em `/tmp` falhou na leitura de
  arquivos gerados. A execução em `/dev/shm` passou e o runner reproduzível
  ficou versionado.
- Provei migração SQL, rollback e reaplicação do índice, `EXPLAIN` antes e
  depois, backup e restore de **40.000 linhas** com o mesmo SHA-256 dos
  dados. O relatório e a versão do comando ficam no índice.
- Rodei a prova de laboratório com Spark 3.5.3 e Delta 3.2.1 no WSL. Carga
  inicial, merge, replay, tombstone e atualização atrasada preservaram os
  hashes Gold da referência DuckDB conforme a fase esperada.
- Flyway, suíte completa do Argus ligada ao broker, stack de observabilidade
  em execução e nova prova MCP cloud seguiram pendentes.
  [Provas pré-cloud](../runbooks/cloud360/PRE_CLOUD.md)

**Commits** `2fd41ee` e `2311375`.

### Planejamento pré-cloud 1.0 · 02/12/2026

- Consolidei na raiz o plano mestre, com os 18 itens originais, passos e
  aceites até o MCP de AWS, Azure e GCP. Criei o roteiro Codex com
  preflight, comandos comprovados e protocolo de registro.
- Liguei os arquivos ao README, AGENTS, histórico, status, changelog,
  decisões e índice de evidências. Conferi os hashes das provas do PR-14 e
  validei **43 links locais**. A revisão de contexto terminou sem itens
  pendentes. Plano mestre ·
  Roteiro Codex

**Commit** `4a93cc5`.

## Plataforma integrada · 03/12/2026

### PR-15 · Observabilidade, carga, AIOps e registro de plataforma

- Li o megaprompt Master Cloud 360 e o adendo de integração. Ambos foram
  reconhecidos por hash e ficaram fora do Git.
- Criei um registro de 26 módulos em 19 camadas, servido pelo dashboard e pelo
  MCP local, e uma auditoria que falha quando algum módulo perde código, teste,
  rota, ferramenta ou evidência.
- Subi o laboratório Compose por perfis, com arquivos fora do Drive, portas
  só em loopback e ambiente sem credenciais cloud.
- O alerta de burn-rate disparou com MTTD de 30,2 s. O AIOps diagnosticou a
  injeção de falha e removeu-a com aprovação do operador. O alerta resolveu
  com MTTR de 105,5 s, e o teardown passou. Resultado: **18/18 PASS** em
  `2ab9af7`. A primeira tentativa falhou, e a causa está no changelog.
- A capacidade foi medida com o gerador stdlib e com o k6. Quatro das oito
  rodadas falharam (thresholds k6, TIME_WAIT, medição de Little) antes da
  versão final. A referência é a 6/6 em `2ab9af7`.
- A avaliação AIOps em 40 cenários sintéticos registrou os resultados como
  saíram: o naive venceu o forecast de horizonte curto, e Holt foi o único
  que avisou a saturação a tempo.
- [Runbook PR-15](../runbooks/cloud360/OBSERVABILITY_AIOPS.md) ·
  [Runbooks SRE](../runbooks/cloud360/SRE_RUNBOOKS.md) ·
  [Auditoria](../audit/INTEGRATION_AUDIT.md) ·
  [Prontidão MCP](../audit/MCP_READINESS.md)

**Commits** `e99b8b3`, `2ab9af7`. 91 testes passaram. Desembolso real: R$ 0.

## Nuvens reais e vitrine Oracle · 08/12/2026

- Kits de deploy com ações `full`, `up` e `down` para AWS (Lambda + HTTP API), Google Cloud (Cloud Run privado) e
  Azure (Functions Consumption), cada um com alvo local de custo zero. As três nuvens reais ficaram no ar ao mesmo
  tempo, o painel mostrou 3 reais e 3 emuladores, e as seis pilhas foram destruídas com verificação
  (chave `clouds_live_2026_12_08`).
- Vitrine pública somente leitura na VPS Oracle Always Free: auditoria só de leitura antes, plano aprovado pelo dono,
  Compose isolado, HTTPS pelo Tailscale Funnel, job e regras no Prometheus existente, logs pelo Alloy/Loki existentes,
  dashboard novo no Grafana e backup externo. Verificação PASS 26/26 (chave `oracle_showcase_2026_12_08`,
  [runbook](../runbooks/cloud360/ORACLE_SHOWCASE.md)).
- O painel passou a classificar cada item em real ativo, desligado após validação, evidência histórica, emulado,
  simulado ou sob demanda.
- Reauditoria completa: 24 provas locais reexecutadas (23/24 PASS), AIOps somente leitura sobre a VPS real com
  simulado de queda medido, AIOps no failover do HAProxy, varredura de 19 serviços AWS no Floci, nível de prova por
  serviço do catálogo (77/232) e auditoria de capacidades e segurança
  ([relatório](../audit/CAPABILITY_AUDIT.md), chave `reaudit_2026_12_08`).
- REAUDITORIA §3-16 fechada, PASS_WITH_FINDINGS.
  - Entregas:
    - catálogo v2 canônico com varredura Floci multicloud;
    - estudo experimental do AIOps;
    - correção do RAG só vetorial (indexação em janelas);
    - lacunas de integração justificadas uma a uma;
    - restore da vitrine fora da VPS;
    - SBOM, licenças e endurecimento por serviço;
    - lock do laboratório;
    - painel consolidado.
  - Rodada completa: 28/30. As 2 falhas, ambas transitórias com o host disputado, passaram sozinhas.
  - Números: 354 testes e 161/232 serviços com prova. Na baseline eram 279 testes e 77/232 serviços.
  - Relatório: [comparativo](../audit/REAUDITORIA_COMPARATIVO.md), chave `reaudit_final_2026_12_08`.

## Continuação registrada

> **03/12/2026:** a prova de observabilidade foi feita no PR-15. A próxima
> implementação é tracing da aplicação, instrumentação da Customer360 e as
> telas do dashboard. O gate MCP_CONNECTION_READY não foi atingido.

A próxima implementação era a prova de observabilidade local em execução.
Flyway e IaC PostgreSQL, o CDC integrado, MLOps, OmniMind/RAG e os perfis de
AWS, Azure e GCP seguem na ordem do plano mestre.
O catálogo v2 e a integração com o Jarvis privado têm dependências
próprias. A autorização de toda nova operação em conta real permanece por
provedor e por operação.

## Credit Risk Lifecycle Lab (08/12/2026)

Prova `py -3.10 -B -m cloud360.credit_risk_proof`, chave `credit_risk_2026_12_08`, três execuções preservadas
(`6609166e8b33`, `fdaee06d6deb`, `59706b2b1a91`), todas PASS_WITH_FINDINGS. Avaliação offline do champion RiskCredit reproduzida a partir dos pins;
ciclo de vida governado só na família sintética; seção Crédito no dashboard; guia de estudo, roteiro de demo e
notebooks 01–10 em [docs/labs/credit_risk](../labs/credit_risk/README.md). Testes: cloud360 405, tools 10.

## Azure & Databricks Engineering Lab (09/12/2026)

Prova local `py -3.10 -B -m cloud360.de_proof`, chave `de_lab_proof_2026_12_09`: run `80480db06d4b` FAIL
(7 colisões de `customer_id` no gerador, preservado) e run `ec029137d55d` PASS 16/16 após a correção com teste.
Notebooks 01–10 PASS (`de_notebooks_2026_12_09`). Guia de estudo, gabarito separado e matriz de rastreabilidade em
[docs/labs/de_lab](../labs/de_lab/README.md).

Sessão Azure real, chave `azure_real_2026_12_09`, nível REAL_AZURE: Databricks premium com Unity Catalog (job 5/5 na
quarta tentativa; as três anteriores falharam por falta de capacidade da VM e por escrita concorrente da auto-compactação,
todas registradas) e ADF com Managed Identity (Succeeded, 559,7 s). Export completo e backup local em
`_private/cloud360/azure/`; ambiente destruído e verificado com 0 recursos. Custo estimado ≈ US$ 0,33, lançamento pendente.
Vitrine Oracle republicada, 26/26 (`oracle_showcase_2026_12_09`).

Limpeza do Google Cloud em 09/12/2026, chave `gcp_lab_cleanup_2026_12_09`: inventário só de leitura sem recurso
residual e exclusão do projeto do laboratório (`DELETE_REQUESTED`, faturamento desligado). MCP registrado como pronto e
testado na AWS real; endurecimento do Coolify adiado e assumido pelo dono, com proteção indireta pela Security List.

A sequência completa dos commits fica disponível no Git.

```powershell
git log --oneline f26489b..HEAD
```
