# Plano mestre Cloud 360

**Revisão do planejamento** 1.1 · 03/12/2026

**Ponto de partida** AWS-Project v0.4.0 + PR-14 · `2311375`

**Desembolso autorizado em nuvem real** R$ 0

**Próxima implementação** Fechar o restante da etapa 1 (traces OTLP e instrumentação da Customer360) e a UI do dashboard para os dados do PR-15. Depois, etapa 2. O estado de cada fase F0–F18 do megaprompt está em [prontidão MCP](docs/audit/MCP_READINESS.md).

O Cloud 360 reúne provas reproduzíveis de infraestrutura, dados, integração
de produtos e governança de agentes. A entrega final deste roteiro é um
MCP por provedor com leitura delimitada, testado localmente e pronto para
uma prova real autorizada. AWS, Azure e GCP compõem o escopo inicial.

[Retomada pelo Codex](CODEX_CONTINUIDADE_CLOUD360.md) ·
[Histórico por etapa](docs/progress/CLOUD360_MASTER.md) ·
[Status](docs/progress/CLOUD360_STATUS.md) ·
[Changelog](docs/progress/CLOUD360_CHANGELOG.md) ·
[Decisões](docs/progress/CLOUD360_DECISION_LOG.md) ·
[Índice de evidências](docs/evidence/cloud360/index.json)

## 1. Escopo e limites

- Preservar a sequência **Floci → SDK/APIs → catálogo e inventário → dashboard → integrações autorais → MCP**. As provas já aprovadas continuam acessíveis durante as próximas etapas.
- Trabalhar com dados sintéticos, emuladores, processos locais e serviços efêmeros. Preservar os pins do [manifesto do ecossistema](ecosystem/repos.json) e o submódulo Enterprise no baseline verificado. Anexos e relatórios completos permanecem na área privada.
- Qualquer chamada a conta real, deploy, exclusão, alteração de plano, credencial ou configuração de recursos cloud exige autorização específica. A preparação local inclui código, configuração, testes e documentação.
- O MCP local do PR-11 é a referência de interface e controle de operações. A preparação dos perfis dos provedores ocorre com fixtures e testes locais. Cada prova real terá escopo e autorização próprios.
- As duas jornadas do plano permanecem separadas. **Customer360** processa atividade de cliente de RetentIQ até Argus, consulta e dashboard. **RiskCredit → Credit Score** trata versionamento, entrega e simulação de inferência de risco. Themis e OmniMind operam nos pontos de integração autorizados de cada fluxo.

## 2. Estado consolidado no PR-14

| Marco | Evidência disponível | Limite ou dependência |
| --- | --- | --- |
| PR-00 e PR-01 · contexto e Jarvis | Auditoria da baseline, inventário e registro local de referências. Onze referências clonadas e verificadas. | A integração com a instalação privada do Jarvis aguarda acesso ao workspace correto. |
| PR-02 · AWS e Azure | S3 e Azure Blob via SDK no Floci. O E2E amplo AWS/Floci passou 13/13. | Evidência do laboratório emulado e das operações testadas. |
| PR-03 · GCP | GCS e Pub/Sub via Floci, com publicação, consumo, ACK e teardown. | BigQuery e demais serviços GCP têm aceites próprios. |
| PR-04 · catálogo e inventário | Prévia v1 e inventários históricos de AWS, Azure e GCP com cinco tipos de recurso. | A fonte canônica v2 e o ZIP do adendo da pesquisa não estavam disponíveis no registro de conflitos. |
| PR-05 a PR-08 · dashboard e dados | Dashboard local. RetentIQ → Pub/Sub → Bronze e replay reconciliado Bronze → Silver → Gold. Gold no dashboard com hashes e proveniência. | A execução conjunta com Spark/Delta e o broker segue na etapa 3 da seção seguinte. |
| PR-09 · RiskCredit → Credit Score | Manifesto, proveniência, oito objetos conferidos e paridade de duas entradas sintéticas. | Transporte em memória. Assinatura, release, drift, rollback e aprovação seguem pendentes. |
| PR-10 · Themis | Contrato, cinco cenários de decisão e cadeia de auditoria. | Consumidor sintético. O runtime OmniMind/RAG segue pendente. |
| PR-11 · MCP local | Quatro ferramentas de leitura por stdio e consulta a inventários históricos de AWS, Azure e GCP. | Perfis finais por provedor e provas em contas reais seguem pendentes. |
| PR-12 · Customer360 | Comando local, endpoint por tenant e cliente, SQLite e página testada em desktop e celular. | A demo atual reprocessa o Bronze já indexado. |
| PR-13 · CDC e pré-cloud | Carga e CDC no DuckDB. Formatação Terraform e configuração Compose de observabilidade passaram em verificações estáticas. | O runtime da stack de observabilidade ficou pendente. |
| PR-15 · plataforma, observabilidade, carga e AIOps | Stack Prometheus/Alertmanager/Loki/Jaeger/Grafana por perfil Compose, alerta de burn-rate disparado e resolvido por remediação governada (18/18 em `2ab9af7`), curva de capacidade e k6, avaliação AIOps, registro de 26 módulos e auditoria global sem ligações quebradas. | O workload instrumentado é sintético. A Customer360 e o pipeline de dados ainda não exportam métricas, e o Jaeger sobe sem spans da aplicação. |
| PR-14 · PostgreSQL e Spark/Delta | PostgreSQL 16.15 aplicou, reverteu e reaplicou o índice. O restore de 40.000 linhas preservou o SHA-256 dos dados. Spark 3.5.3 e Delta 3.2.1 produziram os hashes Gold da referência nas fases verificadas. | Flyway, IaC PostgreSQL, execução integrada do Argus com broker e observabilidade continuam pendentes. A prova Spark foi executada com um script de laboratório no WSL. |

O [histórico por etapa](docs/progress/CLOUD360_MASTER.md) preserva as datas,
entregas, runbooks e transições anteriores. A matriz de operação e a
proveniência ficam na [auditoria Floci](docs/audit/FLOCI_SERVICE_MATRIX.md)
e no [índice de evidências](docs/evidence/cloud360/index.json).

## 3. Ordem de implementação até o MCP das nuvens

### 1. Observabilidade local — parcialmente concluída no PR-15

> **Feito em 03/12/2026:** coleta, painel como código, alerta SLO disparado e recuperado, correlação por `correlation_id` no Loki e teardown, sobre um workload sintético ([runbook PR-15](docs/runbooks/cloud360/OBSERVABILITY_AIOPS.md)). **Falta:** spans OTLP da aplicação e instrumentar a demo Customer360 e o pipeline, o que fecha as lacunas `customer_activity` e `customer360` da [auditoria](docs/audit/INTEGRATION_AUDIT.md).

- Reaproveitar a stack do submódulo Enterprise já fixado. Conferir Compose e imagens locais, testar o daemon Docker e registrar a disponibilidade do runtime. A última prova encontrou o daemon Linux indisponível.
- Instrumentar a demo Customer360 e os pontos disponíveis do pipeline. Expor métricas com rotas, resultados e latências delimitados. Correlacionar API, processamento e logs por ID de execução. Manter payloads e PII fora dos rótulos e registros.
- Exercitar Prometheus/Grafana e a coleta de logs da stack. Incluir indicadores da API e, conforme o runtime estiver disponível, os sinais de Spark e PostgreSQL previstos no plano. Registrar painéis, consultas e a etapa de tracing OpenTelemetry.
- Executar um incidente sintético controlado, demonstrando a condição de falha, a regra de alerta, o acionamento e a recuperação. Registrar o estado final dos processos, redes, volumes e portas usados pelo teste.
- **Aceite:** ingestão e consulta de sinais reais do laboratório, painel conferido, alerta disparado e recuperado, evidência de correlação e teardown. Se a stack completa estiver bloqueada, executar componentes locais disponíveis e registrar qual parte ainda precisa de prova.

### 2. PostgreSQL, Flyway e IaC

- Integrar migrações Flyway versionadas à prova PostgreSQL local. Provar base vazia, avanço de versão em base já populada, reexecução sem reaplicar, detecção de divergência e reconstrução.
- Validar recuperação por migração compensatória ou backup/restore conforme o tipo de alteração. Reutilizar o teste de checksum e o benchmark com `EXPLAIN` do PR-14. Cenários de réplica, atraso, RPO/RTO e failover simulado ficam como extensão do laboratório DBRE.
- Revisar a stack Terraform para PostgreSQL/RDS e preservar o comportamento da stack baseline. Revisar engine e versão parametrizados, rede, backups, observabilidade e implicações de custo. Executar formatação e validação local. Revisar plano quando a geração couber nas condições autorizadas e registrar o bloqueio quando depender de conta real.
- **Aceite:** histórico Flyway verificável, registros preservados após upgrade e recuperação, validação estática do IaC e evidência explícita do que foi possível testar no plano.

### 3. Broker → Argus → Spark/Delta → Customer360

- Tornar a prova Spark/Delta repetível a partir do repositório, com as versões verificadas e diretório de trabalho isolado. Rodar a suíte do Argus no checkout fixado. Usar o [manifesto](ecosystem/repos.json) para confirmar o SHA de origem.
- Ligar o broker ao Bronze, ao processamento incremental e à consulta Customer360. Usar a prova Pub/Sub já aprovada como referência. Preservar Redpanda/Kafka como o caminho descrito no backlog ampliado e registrar de qual broker cada prova veio.
- Testar carga inicial, inserção, atualização, reentrega, replay idempotente, evento atrasado, conflito e exclusão lógica. Comparar checkpoints, contagens e hashes do Gold com a referência verificada. Provar que estados divergentes bloqueiam a publicação.
- Documentar a linhagem e o procedimento de reprocessamento. Reutilizar a demo em um comando. Orquestração, benchmark adicional de Spark e comparação com a baseline seguem como extensões do plano de dados.
- **Aceite:** evidência do evento até os insights por cliente, com os cenários negativos, hashes, isolamento por tenant e instruções de reprodução.

### 4. MLOps RiskCredit → Credit Score

- Evoluir o contrato versionado com assinatura e verificação local do manifesto e dos hashes. Exercitar rejeição de artefato alterado, incompatível ou fora do escopo permitido.
- Testar paridade com amostras de referência, gate de promoção, versão anterior, rollback e rastreabilidade do registro. Exercitar drift, alertas e, quando aplicável ao cenário local, shadow/canary em fixtures. Medir latência e qualidade no escopo sintético do laboratório.
- Preservar `PendingManualApproval` para o modelo real até uma aprovação independente. Qualquer teste de aprovação usa dados e artefatos de laboratório.
- **Aceite:** candidato válido aceito pelo fluxo local, artefato inválido bloqueado, regressão de paridade identificável e rollback confirmado por teste. O relatório distingue o caminho de publicação em memória e quaisquer transportes adicionais testados.

### 5. OmniMind/RAG com governança

- Conectar o OmniMind fixado ao Themis e às ferramentas do MCP local do Cloud 360. Usar fontes rastreáveis e dados sintéticos, com execução local ou determinística conforme o runtime autorizado.
- Validar autorização por ferramenta e tenant, recusa de ações fora do escopo, bloqueio de PII de teste e tratamento de instruções indevidas encontradas em conteúdo recuperado. Confirmar o fluxo de revisão humana para ações fora do perfil de leitura.
- Exercitar respostas com fontes em um conjunto fixo de casos e registrar latência, cobertura das fontes, erros de ferramenta e rastreamento. Registrar quais cenários usaram um modelo local e quais usaram um consumidor de teste.
- **Aceite:** evidência do OmniMind integrado com respostas fundamentadas, fronteiras por tenant e trilha de auditoria verificadas. LLM hospedado permanece condicionado ao escopo e custo autorizados.

### 6. Preparar os perfis MCP por provedor

- Inventariar servidores e versões oficiais aplicáveis, ferramentas anunciadas, recursos suportados, configuração de identidade e caminhos de auditoria. Fazer a revisão com as versões que estiverem vigentes na implementação. Preservar os perfis históricos.
- Definir uma lista explícita de leituras para cada provedor. Limitar conta, assinatura ou projeto, região quando aplicável e tipos de recurso. Considerar um catálogo de ferramentas diferente para cada nuvem.
- Preparar configurações locais, fixtures e testes para descoberta de ferramentas, resposta esperada, credencial ausente, escopo incorreto, ferramenta não permitida e tentativa de escrita. Conferir que o perfil selecionado para a prova não apresenta execução genérica de comandos, escrita ou acesso a credenciais.
- Preparar controles de FinOps do plano, incluindo revisão de custo por operação, rastreabilidade, etiquetas e TTL onde se aplicarem a recursos de laboratório e procedimento de encerramento. Orçamento e alertas são sinais de monitoramento no roteiro.
- **Aceite:** matriz AWS/Azure/GCP com operações, identidade, auditoria, custo revisado e prova local anexada. Identidades, contas e credenciais reais entram somente com aprovação específica.

| Provedor | Evidência atual | Próximo passo de preparação |
| --- | --- | --- |
| AWS | S3 e baseline ampla no Floci. Existe uma prova histórica do perfil real em 12/11/2026. | Revisar a superfície do perfil histórico, o escopo IAM e a lista de leituras candidatas. Validar um perfil restrito no laboratório antes de qualquer nova consulta real. |
| Azure | Operações Blob via SDK aprovadas no Floci. | Selecionar a ferramenta e o recorte de assinatura ou grupo de recursos. Testar as operações escolhidas com emulador ou fixtures. ARM, ADLS, versionamento e políticas têm evidência separada quando selecionados. |
| GCP | GCS e Pub/Sub aprovados no Floci. Pub/Sub participou do fluxo RetentIQ → Argus. | Selecionar a ferramenta e o recorte por projeto. Testar GCS/Pub/Sub no perfil escolhido. BigQuery e Data Fabric seguem como extensões com aprovação própria para uso real. |
| OCI | Categoria prevista no catálogo. | Trilha posterior. O primeiro ciclo cobre AWS, Azure e GCP. |

### 7. Consolidar a entrega antes da prova real

- Atualizar o histórico, changelog, status, decisões, runbooks e índice no fim de cada fatia. Registrar versão, commit, fixture, escopo, hash, resultado e próximo passo.
- Consolidar uma demo local reproduzível, a matriz de capacidades por provedor, ADRs, arquitetura e exemplos de uso. O plano de portfólio também preserva a trilha de README PT/EN, vídeo de demo e matriz de competências.
- Conferir que as evidências podem ser reproduzidas no escopo declarado e que os perfis locais passam sem dependência de uma conta real. Documentar as restrições externas pendentes.
- **Aceite:** alguém consegue executar a demo e as verificações locais a partir dos runbooks, localizar os artefatos e distinguir os estados de verificação.

## 4. Etapa final do MCP em contas reais

A aprovação é **por provedor e por operação**. Antes do primeiro teste real,
registrar a conta ou o projeto alvo no contexto privado, identidade,
operações autorizadas, limites de escopo, custo previsto, janela e forma
de encerrar a sessão. Acesso histórico e credenciais existentes não
substituem a autorização para uma execução nova.

1. Revisar as provas locais e os controles do perfil. Conferir os escopos de leitura, os registros de auditoria e o orçamento autorizado.
2. Solicitar autorização específica para a menor prova útil de cada provedor. Manter `SKIP` para contas ou operações ainda sem autorização.
3. No provedor autorizado, testar descoberta e uma leitura expressamente permitida. Conferir a identidade usada, o resultado esperado, os campos expostos, a auditoria e o encerramento da sessão.
4. Registrar resultado por provedor, commit, versão do perfil, método, escopo, custo observado ou verificação pendente, SHA-256 e limitações. Credenciais e dados de conta ficam na área privada.
5. Fechar a etapa com uma matriz AWS/Azure/GCP que permita distinguir leitura real aprovada, laboratório local e itens fora do escopo autorizado.

## 5. Pendências paralelas e extensões

- **Catálogo v2:** obter a fonte canônica e o material complementar faltante, validar hashes, conferir diferenças com a prévia v1, registrar conflitos e importar com validação. Até a entrega da fonte, manter a prévia histórica identificada.
- **Jarvis privado:** confirmar a instalação e o workspace autorizados, comparar pins, revisar dados privados e sincronizar conforme o [runbook Jarvis](docs/integrations/JARVIS_WORKSPACE.md). O registro local já permite continuar a trilha.
- **AWS-LITE, EKS avançado e Databricks/Unity Catalog:** trilhas do plano ampliado, condicionadas a aprovação de ambiente, custo e finalidade. Incluem deploy, GitOps, autoscaling, métricas gerenciadas ou execução em workspace real conforme o caso.
- **Plataforma e estudos complementares:** DMS, PITR gerenciado, Azure/GCP adicionais, RAG hospedado, Teradata e Power BI reais seguem o escopo de seus próprios laboratórios. A prova local é a prioridade deste roteiro.
- **Materiais e anexos de curso:** quando chegarem, inventariar origem, licença, SHA-256 e relação com os itens do backlog. Preservar originais e decisões no registro de contexto.

## 6. Rastreabilidade do backlog original

A nomenclatura abaixo foi preservada do [Plano Master Argus AWS Data AI](docs/plans/Plano_Master_Argus_AWS_Data_AI_2026.md#10-backlog-operacional--primeira-rodada-recomendada).
Os estados são o recorte das evidências do AWS-Project até o PR-14.

| Item | Estado de referência | Continuação |
| --- | --- | --- |
| MASTER-001 · baseline e inventário dos repositórios | Auditoria F0 e manifesto com pins | Ampliar a matriz se novas fontes alterarem a baseline. |
| MASTER-002 · customer_activity.v1 | Contrato e fluxo sintético validados | Reusar o contrato no fluxo integrado. |
| MASTER-003 · broker e Spark/Delta | Provas do broker e do CDC em execuções distintas | Etapa 3. Fechar a execução integrada. |
| MASTER-004 · insights e UI | Demo em loopback PR-12 | Etapa 3. Ligar à execução completa. |
| MASTER-005 · PostgreSQL/Flyway | SQL local e rollback provados | Etapa 2. Integrar Flyway. |
| MASTER-006 · performance SQL e restore | EXPLAIN e backup/restore comprovados em fixture local | Etapa 2. Reusar como aceite de upgrade e recuperação. |
| MASTER-007 · RDS PostgreSQL | Baseline formatada | Etapa 2. Revisar IaC PostgreSQL e condições do plano. |
| MASTER-008 · manifesto e serving | Compatibilidade, hashes e paridade sintética | Etapa 4. Assinatura e prova de release local. |
| MASTER-009 · drift, registro e release | Aprovação manual pendente | Etapa 4. Provar promoção, bloqueio e rollback com fixtures. |
| MASTER-010 · MCP/RAG governado | MCP local validado | Etapas 5 e 6. OmniMind, avaliação e perfis. |
| MASTER-011 · gate Themis | Política e auditoria com consumidor sintético | Etapa 5. Provar consumidor autoral e isolamento por tenant. |
| MASTER-012 · observabilidade | Coleta, painel, alerta e recuperação provados no PR-15 | Etapa 1. Tracing da aplicação e instrumentação da Customer360. |
| MASTER-013 · OIDC, orçamento, tags e cleanup | Controles e baseline históricos | Etapa 6. Revisar configuração e preflight local. Conta real exige autorização. |
| MASTER-014 · AWS-LITE | Trilha dedicada | Condicionada a autorização específica. |
| MASTER-015 · ArgoCD/EKS | Trilha avançada | Condicionada ao ambiente e orçamento da trilha. |
| MASTER-016 · EKS, escala e SRE | Trilha avançada | Condicionada ao ambiente e orçamento da trilha. |
| MASTER-017 · Databricks real | Trilha opcional | Condicionada a workspace e orçamento aprovados. |
| MASTER-018 · portfólio | Evidências e demo locais disponíveis | Etapa 7. Consolidar o material de reprodução, arquitetura e apresentações. |

## 7. Histórico deste plano

| Data | Revisão | Registro |
| --- | --- | --- |
| 2026-12-03 | 1.1 | Registra o PR-15, o megaprompt Master Cloud 360 e o adendo de integração. O mapa das fases F0–F18 fica em [MCP_READINESS.md](docs/audit/MCP_READINESS.md). |
| 2026-12-02 | 1.0 | Consolida a revisão do backlog após o PR-14, detalha ordem, aceites, dependências e autorização por provedor. O histórico de execução fica em [CLOUD360_MASTER.md](docs/progress/CLOUD360_MASTER.md) e os detalhes de mudanças no [changelog](docs/progress/CLOUD360_CHANGELOG.md). |
