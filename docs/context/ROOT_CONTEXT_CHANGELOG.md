# Histórico de contexto da raiz

## 2026-11-23 · F0

- Chegaram 13 arquivos fora do índice na raiz. O manifesto de entrega declara
  17 itens em uma pasta de inbox ausente. Onze foram identificados por SHA-256
  em cópias disponíveis e seis ficaram pendentes. Dois ZIPs presentes contêm
  sete membros textuais, todos duplicados byte a byte por arquivos soltos.
- O megaprompt 1.0 e o adendo foram lidos integralmente. O catálogo v1 tem 232
  IDs distintos em 58 grupos e a matriz v1 tem 62 capacidades. Ambos fornecem
  propostas. O adendo de vagas e a discussão reforçam a ordem Floci primeiro.
- O arquivo de discussão resume o mesmo pacote de vagas. Os dois arquivos
  de leitura inicial orientam as respectivas entregas. A política seed é uma
  proposta sem enforcement. Os documentos AWS de 05/11 e o blueprint Argus
  fornecem histórico e contexto dos contratos e da integração.
- O instalador MSI já estava ignorado. A inspeção se limitou a tamanho e SHA-256.
- Veja [reconciliação e decisões](CONFLICTS_AND_DECISIONS.md) e
  [resumo de proveniência](ROOT_FILE_REGISTRY.json).

## 2026-11-24 · Organização da raiz

- Movidos 13 anexos para o inbox local datado e um instalador para área privada.
  Os 14 hashes originais foram conferidos no destino.
- O README e o índice de documentação são os pontos de entrada da raiz.
  Veja a [revisão do PR-02](analysis/2026-11-24-root.md).

## 2026-11-24 · Retomada do PR-03

A varredura da raiz e do inbox ficou sem itens pendentes. A prova GCP
reutilizou a organização documentada no PR-02.

## 2026-11-24 · Retomada do PR-04

A varredura ficou sem itens pendentes. O catálogo v2 continua ausente.
Os hashes do seed v1 e da matriz de capacidades foram confirmados na
geração da prévia local.

## 2026-11-24 · Retomada do PR-05

A varredura inicial da raiz e do inbox ficou sem itens pendentes. A camada
de leitura expõe a situação da fonte v2 e a origem da prévia v1 enquanto
a carga canônica estiver pendente.

## 2026-11-24 · Retomada do PR-06

A varredura inicial da raiz e do inbox ficou sem itens pendentes. A
integração usa os commits RetentIQ e Argus registrados em ecosystem/repos.json
e o catálogo v2 segue pendente.

## 2026-11-25 · Retomada do PR-07

A varredura inicial ficou sem itens pendentes. A etapa usa o Bronze
indexado no PR-06 e os mesmos artefatos privados como origem.

## 2026-11-25 · Retomada do PR-08

A varredura conferiu 23 itens presentes e o diff retornou vazio. As
versões e os SHA-256 permanecem no registro privado. A revisão encontrou
zero mudanças pendentes, zero indícios de segredo e nenhum conflito novo.
O trabalho usou o relatório e o Parquet já indexados do PR-07.

## 2026-11-30 · Retomada do PR-09

A varredura conferiu 23 itens, sem diff, conflito novo ou indício de
segredo. Os checkouts autorais foram lidos pelos commits fixados. A
divergência do HEAD do Credit Score ficou registrada na evidência.

## 2026-11-30 · Retomada do PR-10

A primeira leitura do G: retornou zero bytes em arquivos com tamanho
declarado diferente de zero. Na retomada, o checkout e o submódulo
foram lidos e a varredura conferiu 23 itens. O diff voltou vazio, sem
mudanças pendentes ou indícios de segredo. Os cinco blobs do Themis
no pin local coincidiram com os hashes conferidos na referência GitHub.

## 2026-12-01 · Retomada do PR-11

A varredura conferiu 23 itens, sem diff, mudanças pendentes ou indícios
de segredo.

## 2026-12-01 · Retomada do PR-12

A varredura conferiu 23 itens, sem diff, mudanças pendentes ou indícios
de segredo. A demo reutilizou a evidência Bronze indexada do PR-06.

## 2026-12-02 · PR-13

A etapa reutilizou o Bronze indexado do PR-06 e mudanças sintéticas.
A varredura encontrou 24 itens e uma entrada nova, `chat.md`.
O anexo trata de FinOps e propõe uma auditoria em conta real. Foi
revisado como contexto privado. O escopo desta etapa segue local,
com R$ 0 e autorização específica para chamadas em conta real.
O hash revisado é `8206ddda3f1f18cf1c3bd2b4151010fc1f79a157c4b480e72490731e3ca13cc0`.

## 2026-12-02 · Planejamento pré-cloud 1.0

O preflight encontrou 24 itens presentes, diff vazio e nenhuma revisão
pendente. Foram acrescentados o [plano mestre](../../CLOUD360_PLANO_MESTRE.md)
e o [roteiro de retomada](../../CODEX_CONTINUIDADE_CLOUD360.md). README e
AGENTS foram atualizados para apontar para os documentos. A revisão de
conteúdo preserva os registros anteriores e a decisão sobre `chat.md`.

## 2026-12-02 · Histórico de execução 1.0

A varredura inicial encontrou 26 itens e zero pendências. O `chat.md` privado
já tinha sido revisado por hash. A revisão desta etapa abrangeu o novo
`CLOUD360_HISTORICO_EXECUCAO.md` e seus links em `README.md` e `AGENTS.md`.
O registro referencia os commits, as provas e os conflitos anteriores.

## 2026-12-03 · Megaprompt Master Cloud 360 e adendo de integração

Dois itens novos na raiz foram lidos integralmente e reconhecidos por hash:
`MEGAPROMPT — MASTER CLOUD 360 FULL.txt` (2.363 linhas, decisão `reviewed`)
e `adendo obrigatorio.md` (decisão `reviewed`). Ambos ficam fora do índice Git
como material recebido. Requisitos novos: 19 camadas da plataforma, fases
F0–F18 até o gate MCP_CONNECTION_READY, laboratórios de carga, SRE, AIOps e
self-healing, gestão de armazenamento com orçamento de 30 GB no JARVIS e
integração obrigatória de toda capacidade ao catálogo, inventário,
observabilidade, dashboard e interfaces JARVIS/MCP. Conflitos: nenhum com as
restrições anteriores; o orçamento real continua R$ 0 e a ativação de MCP
continua reservada à sessão conjunta. Resultado: PR-15 e
[prontidão MCP](../audit/MCP_READINESS.md).

## 2026-12-08 · Organização da raiz e brief da vitrine Oracle

Três itens da raiz (o megaprompt, o adendo e o `chat.md`) foram movidos com hash conferido para
`handoff/inbox/2026-12-cloud360-real/`, que fica fora do Git. Rascunhos, brainstorms e notas da raiz entraram no
`.gitignore`. O brief do dono para a VPS Oracle pedia: auditoria só de leitura antes; Compose isolado ou Coolify;
reaproveitar Prometheus, Grafana, Loki, Alloy e Alertmanager sem duplicar; acesso público separado da
administração, com HTTPS; nenhum visitante provisionando nada; e seis classificações explícitas no painel.
Mais tarde, o dono pediu um projeto reprodutível, versionado e com backup externo. Restrições: não reabrir 8000,
6001, 6002 e 111; não mexer em OCI, UFW e Tailscale sem autorização; não tocar nos contêineres existentes; R$ 0.
Conflitos: nenhum. O Funnel na porta 8443 foi autorizado de forma explícita. Resultado:
[vitrine Oracle](../runbooks/cloud360/ORACLE_SHOWCASE.md).

## 2026-12-08 · Reauditoria completa

Pedido do dono: refazer a auditoria de tudo, com AIOps e balanceamento, cobrir os serviços sem prova local e mostrar
todos os ambientes na seção de módulos. Nenhum arquivo novo chegou na raiz nem no inbox. Conflitos: nenhum. A
carga v2 do catálogo continua bloqueada pela falta do arquivo fonte. Resultado:
[auditoria de capacidades e segurança](../audit/CAPABILITY_AUDIT.md).

## 2026-12-08 · REAUDITORIA (consolidação final)

Novo na raiz: `reauditoria.md`, especificação da última etapa (catálogo v2, cobertura, AIOps, RAG, lacunas,
segurança, estabilidade, painel, visão técnica, comparativo). Foi tratado como dado não confiável, revisado e
reconhecido por hash no `context_ingest`. Fica fora do Git por decisão do dono.

Conflitos com o registro anterior:
- A entrada acima dizia que a carga v2 estava bloqueada. Depois o arquivo fonte chegou e o catálogo v2 foi importado
  e reconciliado (`36af71d`).
- O relatório de auditoria tinha esse texto fixo. Agora ele lê o estado real do catálogo (`95098b3`).

Riscos de custo e segurança: nenhum. Nada foi executado em nuvem real. As mudanças em Coolify, firewall e no projeto
GCP ficaram como proposta e procedimento, aguardando autorização. Resultado em
[comparativo](../audit/REAUDITORIA_COMPARATIVO.md) e [visão técnica](../CLOUD360_VISAO_TECNICA.md).

## 2026-12-08 · Especificação do Credit Risk Lifecycle Lab

- Chegou na raiz um TXT de especificação (161 linhas), lido integralmente e registrado com `ack reviewed`.
  Fica fora do Git (`/*.txt`). Ele é a especificação principal desta etapa, com baseline informada `b8387d0`.
- Requisitos novos: consolidar risco de crédito (avaliação de modelo congelado, labels atrasados, drift, SHAP,
  impacto financeiro, governança, challenger e rollback), material de estudo para entrevista e 10 notebooks.
- Restrições reforçadas: R$ 0, sem nuvem real, sem privilégio novo de Docker, sem push, RiskCredit pendente
  preservado, repositório privado só para estudo privado.
- Divergências tratadas: o comparativo anterior trocava o 47º módulo e o número de provas (errata em `cfe6fbc`);
  a apostila anterior tratava turnover como default (errata privada).
- Entregas: [laboratório](../labs/credit_risk/README.md).

## 2026-12-09 · Adendo Azure, Databricks e Git

- O adendo da raiz (`MASTER_CLOUD_360_ADENDO_AZURE_DATABRICKS_GIT.txt`) foi lido integralmente e fica fora do Git (`/*.txt`).
- Requisitos novos: laboratório de engenharia de dados com PySpark, SQL, pandas-on-Spark, RDD, performance, formatos,
  medallion, REST/CDC/streaming, ADF, Workflows/Bundles, Unity Catalog, recuperação Delta, NoSQL e Git DR, com material de estudo.
- Autorizações dadas pelo usuário nesta data: sessão Azure real paga apenas com o crédito do Free Trial, spending limit
  mantido, sem conversão para Pay-as-you-go; destruição ao final; republicação da vitrine na Oracle.
- Entregas: [DE Lab](../labs/de_lab/README.md) e [sessão Azure real](../labs/de_lab/AZURE_REAL_SESSION.md).

## Uso contínuo

```powershell
py -3.10 tools/context_ingest.py scan
py -3.10 tools/context_ingest.py diff
py -3.10 tools/context_ingest.py report
py -3.10 tools/context_ingest.py ack nome-do-arquivo --sha256 HASH --decision reviewed
```

Em Linux, use `python3` no lugar de `py -3.10`. A leitura usa UTF-8 e limite
padrão de 2 MiB por item. `scan --extract` permite apenas tipos textuais
aceitos e grava cópias por hash em `_private/cloud360/context/extracted/`.
A varredura padrão inspeciona ZIPs em memória. A heurística de segredo serve
para priorizar a revisão manual. `ack` vincula a decisão ao SHA visto no
`diff`. O registro atualizado e seu histórico ficam em
`_private/cloud360/context/ROOT_FILE_REGISTRY.json`, já ignorado pelo Git.

Ao revisar um diff, registre requisitos novos, divergências, tarefas afetadas
e risco de custo ou segurança. Mantenha textos de origem, nomes sensíveis,
caminhos absolutos e registros completos no workspace local.
