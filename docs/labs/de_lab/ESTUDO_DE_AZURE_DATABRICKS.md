# Estudo · Azure, Databricks, Spark, NoSQL e Git para entrevistas de engenharia de dados

Este guia tem uma ficha por pergunta original da entrevista. Cada ficha traz: conceito em linguagem simples, resposta de
30 a 60 segundos, código ou comando, trade-off, resultado medido neste laboratório e limite.

Os números vêm de duas fontes:

- a prova local completa `cloud360-de-lab-ec029137d55d` (16/16 PASS, [DE_REPORT.md](DE_REPORT.md));
- a sessão Azure real de 09/12/2026 ([AZURE_REAL_SESSION.md](AZURE_REAL_SESSION.md)).

Gabarito dos exercícios: [GABARITO_EXERCICIOS.md](GABARITO_EXERCICIOS.md).

> **Honestidade de narrativa (regra deste material).** Não diga que usou ADF, Azure Databricks, Unity Catalog ou RDD
> em produção ou em emprego anterior. O que você pode dizer, e provar, é: *"montei um laboratório reproduzível com
> Spark/Delta reais, executores locais equivalentes e uma sessão curta em Azure real: Databricks Premium com Unity
> Catalog e ADF disparando o job por Managed Identity, com custo de centavos e o ambiente destruído no fim."*
> Na apresentação pessoal, não afirme doutorado em curso se ele estiver interrompido.
>
> **Formato de resposta:** resposta direta primeiro, depois a técnica específica, um exemplo, uma métrica e só então o trade-off.

---

## F1 · NoSQL: como modelar documentos de propostas por tenant e cliente?

**Conceito.** Em NoSQL você começa pelos **padrões de acesso**, não pelo modelo. A *partition key* decide onde cada
documento mora e quais consultas leem uma partição só. Arquivos grandes ficam no object storage; o banco guarda URI,
hash, tamanho e classificação.

**Resposta (45 s).** "Eu listo primeiro as consultas: buscar proposta por id, listar propostas de um cliente e montar a
fila de um tenant por status. A partition key precisa ter cardinalidade alta e acesso distribuído. `tenant_id`
sozinho cria partição quente: no meu teste, um tenant concentrou 35 % dos documentos. `customer_id` distribui bem,
mas a fila do tenant vira fan-out. Por isso uso chave hierárquica `tenant_id + customer_id`, um índice para a fila e,
para o point read, `id` mais partition key. Medi isso num equivalente OSS: point read p95 de 0,12 ms com a chave
completa, contra 1,3 ms quando falta o `customer_id` e a consulta lê as 16 partições."

**Código.** [`cloud360/data_engineering/nosql.py`](../../../cloud360/data_engineering/nosql.py) (PostgreSQL 16 JSONB,
layout L1 = jsonb+GIN, layout L2 = hash-particionado por `(tenant_id, customer_id)` em 16 partições).

**Trade-off.**

| Ganha | Paga |
|---|---|
| Chave hierárquica: point read e lista por cliente numa partição | A fila do tenant ainda lê todas as subpartições do tenant |
| Índice ou contêiner separado para a fila | Custo de escrita e indexação maior |

**Resultado medido (500 mil documentos, 296.570 clientes, 50 tenants).**

| Acesso | p95 L1 (jsonb+GIN) | p95 L2 (particionado) |
|---|---|---|
| AP1, point read | 0,225 ms | **0,121 ms** (1 partição) |
| AP2, por cliente | 0,550 ms | **0,131 ms** |
| AP3, fila do tenant | 3,47 ms | **0,346 ms** |

- O tenant `t00` tem 175.172 documentos (35 %).
- AP1 no L2 **sem** `customer_id` leu as 16 partições (1,29 ms).

**Limite.** PostgreSQL não é Cosmos DB: não há RU, consistência configurável nem particionamento físico gerenciado.
**Não invente números de RU.** O Floci não suporta Cosmos (`UNSUPPORTED`).

---

## F2 · pandas, pandas API on Spark e PySpark: qual a diferença?

**Conceito.**

- `import pandas as pd` roda num processo só (driver/host) e fica limitado à RAM daquela máquina.
- `import pyspark.pandas as ps` mantém a sintaxe do pandas, mas planeja pelo Catalyst e executa distribuído.
- `pyspark.sql.functions as F` é o DataFrame nativo do Spark, que dá controle total do plano.

**Resposta (40 s).** "pandas é ótimo até caber na memória de uma máquina. A pandas API on Spark é uma ponte: dá para
migrar código pandas sem reescrever, mas o índice distribuído padrão tem custo. Para pipeline de produção eu uso o
DataFrame do Spark com funções nativas. Nunca trago milhões de linhas para o driver com `toPandas()` ou `collect()`;
agrego antes e trago o resultado pequeno."

**Código.**

```python
import pandas as pd; import pyspark.pandas as ps; from pyspark.sql import functions as F
pd.read_parquet(p)       # um processo
ps.read_parquet(p)       # sintaxe pandas, plano Spark
spark.read.parquet(p).groupBy("customer_id").agg(F.sum("amount"))   # DataFrame nativo
```

**Resultado medido (1 milhão de linhas, top-20 clientes, mesmo resultado nas quatro APIs).**

| API | frio (s) | quente, mediana (s) |
|---|---|---|
| pandas | 3,04 | 2,62 |
| DataFrame Spark | 2,34 | **0,72** |
| pandas API on Spark | 2,36 | 0,96 |
| RDD | 8,15 | 6,48 |

**Trade-off.** pandas não tem overhead de cluster, mas não escala. A pandas API on Spark facilita a migração, mas não
é de graça.

**Limite.** São 4 núcleos locais. O ganho relativo não se extrapola para cluster.

---

## F3 · Git: alguém fez force push e apagou commits da main. Como recuperar?

**Conceito.** Commits "perdidos" continuam no banco de objetos até o `gc`. O **reflog** registra para onde cada ref
apontou. O reflog é local e expira.

**Resposta (60 s).**

1. Congelo pushes e automações.
2. Acho o SHA bom no reflog (`git reflog show main`, `refs/remotes/origin/main`), em outros clones, na CI ou em tags.
3. Antes de mexer em qualquer coisa, crio `rescue/good` e `rescue/bad`.
4. Prefiro recuperar **sem reescrever**: merge, revert ou cherry-pick, com review.
5. Se for preciso restaurar o ref e a equipe autorizar, uso `git push --force-with-lease=refs/heads/main:<sha-ruim> origin <sha-bom>:refs/heads/main`.
   O lease falha se alguém tiver mudado a main nesse meio-tempo.
6. Depois proponho branch protection: PR, checks, bloqueio de force push e de delete, e CODEOWNERS.

**Código.** [`cloud360/data_engineering/git_dr.py`](../../../cloud360/data_engineering/git_dr.py): sandbox com origin
*bare* temporário, sem remoto real.

**Resultado medido.** 11 incidentes, todos recuperados:

- force push recuperado por `main@{1}` do reflog do origin;
- `--force-with-lease` **recusado** com informação desatualizada;
- `reset --hard` recuperado por `HEAD@{1}`;
- branch apagada encontrada no reflog;
- revert, cherry-pick e conflito de rebase com abort;
- tag apagada restaurada (mesmo objeto);
- worktree;
- bundle com `fsck` limpo;
- política de proteção testada offline, com o payload do GitHub gerado e **não enviado**.

**Trade-off.** Recuperar sem reescrever preserva a história e quem já fez pull. Reescrever deixa a história limpa,
mas obriga todo mundo a ressincronizar.

**Limite.** O reflog não existe no servidor e expira. Não rode `gc` nem `prune` durante o incidente.

---

## F4 · Performance Spark: o job está lento. O que você olha?

**Conceito.** O tempo de um job Spark costuma estar em **shuffle** (dados cruzando a rede), **skew** (uma tarefa
gigante), **spill** (memória insuficiente indo para disco), partições demais ou de menos, e Python UDF no lugar de
builtin.

**Resposta (60 s).** "Abro a Spark UI e o `explain('formatted')`. Olho estágios, tarefas p50/p95/máx, shuffle
read/write, spill e GC. As correções vêm em ordem:

1. filtrar e selecionar cedo;
2. usar builtin em vez de UDF;
3. broadcast só para dimensão realmente pequena;
4. AQE para coalescer partições e tratar skew;
5. salting só se a chave quente continuar dominando.

Cache só quando há reuso, materializado e com unpersist depois. Provo que o resultado é idêntico antes e depois, e
ganho negativo também conta como resultado."

**Resultado medido (mediana quente, 4 núcleos).**

| Cenário | 100 mil | 1 milhão | 5 milhões | Observação |
|---|---|---|---|---|
| Join broadcast vs sort-merge | 0,68 vs 0,76 s | 0,49 vs 0,85 s | **1,55 vs 3,87 s** | shuffle no broadcast: ~1,4 KB contra 65,9 MB no SMJ (5 mi) |
| Skew 30 %, AQE off vs on | 0,72 vs 0,52 s | 0,75 vs 0,79 s | **4,01 vs 2,85 s** | `aqe_skew_join_applied=false` em 100 mil: o ganho veio do coalesce |
| Salting | 0,95 s | 1,34 s | 3,43 s | shuffle 93 MB (5 mi): **piorou** frente ao AQE |
| 200 partições sem AQE vs com coalesce | 1,50 vs **0,32 s** | 1,33 vs 0,72 s | 1,59 vs 1,25 s | 205 tarefas → 6 a 11 |
| Cache frio vs quente | 0,28 vs 0,22 s | 1,04 vs **1,08 s** | 0,94 vs 0,86 s | em 1 milhão o cache **não ajudou** |
| Leitura particionada com pruning vs scan completo | 0,16 vs 0,17 s | 0,24 vs 0,34 s | **0,17 vs 0,77 s** | |

**Trade-off.** Broadcast elimina o shuffle, mas a dimensão precisa caber em cada executor. Salting distribui a chave
quente, mas multiplica o shuffle e exige reagregação.

**Limite.** Os números são de 4 núcleos numa máquina só, com contenção declarada. Photon e liquid clustering não
foram medidos.

---

## F5 · Filtro: transações acima de R$ 1.000 nos últimos 30 dias

**Conceito.** "Últimos 30 dias" precisa de uma `data_ref` explícita. A janela é `[data_ref − 29, data_ref]`
**inclusiva**, com 30 datas de calendário. O fuso da regra de negócio (America/Sao_Paulo) é diferente do fuso de
persistência (UTC). Dinheiro é `DecimalType`, nunca `float`.

**Resposta (45 s).** "Fixo `as_of` para o resultado ser reprodutível. Converto o timestamp UTC para a data de negócio
em BRT, filtro `amount > 1000.00` em Decimal, status aprovado e a janela inclusiva, excluindo futuro e nulos. Para a
variante por cliente, faço `groupBy` e `sum > 1000`. Testo as bordas: exatamente 1000 não entra; 23:59 BRT do dia
anterior, que em UTC já é o dia seguinte, não entra. Confiro no `EXPLAIN FORMATTED` se houve partition pruning e
predicate pushdown."

**Código.**

```python
d = F.to_date(F.from_utc_timestamp("txn_ts", "America/Sao_Paulo"))
tx.where((F.col("amount") > F.lit(1000).cast("decimal(18,2)")) & (F.col("status") == "APPROVED")
         & d.between(F.date_sub(F.lit(as_of).cast("date"), 29), F.lit(as_of).cast("date")))
```

**Resultado medido.**

- **Local (1 milhão):** DataFrame = SQL = pandas, com **134.026** linhas, soma R$ 356.174.118,73 e checksum idêntico.
  - O plano mostra `PartitionFilters` na data e `PushedFilters` em `amount` e `status`.
  - O scan leu **30 de 91** partições.
  - As 7 bordas deram corretas.
  - A soma em Decimal (1.250.178.185,75) e em double (…185,7499998) diferem em 2·10⁻⁷.
- **Azure Databricks real (200 mil, DBR 18):** DataFrame = SQL = **63.177** linhas, com 19.106 clientes acima de R$ 1.000.

**Limite.** O pushdown depende do layout e da expressão: um filtro sobre uma coluna derivada não é empurrado.

---

## F6 · Medalhão: o que vai em cada camada?

**Conceito.** As camadas são definidas por **qualidade e finalidade**, não pela extensão do arquivo.

| Camada | Conteúdo |
|---|---|
| Landing/Raw | Payload original, status HTTP, cursor, `ingestion_id`, hash |
| Bronze | Delta append com metadados |
| Silver | Dados tipados, deduplicados, com MERGE incremental de CDC e quarentena |
| Gold | Fatos e features point-in-time, KPIs, janelas de monitoramento |

**Resposta (50 s).** "Landing guarda exatamente o que veio, para eu poder reprocessar. Bronze é append com
`ingest_ts`, `source` e hash. Na Silver tipo os dados, deduplico, aplico CDC por número de sequência, de modo que um
evento atrasado nunca sobrescreve estado novo, e mando para quarentena o que viola o contrato. Na Gold monto features
point-in-time sem leakage. Reconcilio contagens por camada: válidos + rejeitados + duplicatas = recebidos."

**Resultado medido.**

| Etapa | Números |
|---|---|
| REST paginada | 102 páginas, 102.000 registros, 500 inválidos, 2.000 duplicatas, schema drift a partir da página 51, 1×429, 1×500, página repetida pulada por idempotência |
| CDC | 2.440.260 eventos, 24.161 duplicatas, 20.272 atrasados, 1.756 inserts fora de ordem |
| Gold contra o oráculo | 99.500 linhas, 500 em quarentena por design, 0 faltando, 0 inesperadas, 0 divergências de label |
| Azure real | MERGE de CDC com 2.000 deletes, e o evento atrasado perdeu para o mais novo |

**Achado.** Na escala de 100 mil, 7 IDs de cliente colidiam no gerador sintético. O Gold, que junta por cliente,
divergiu corretamente do oráculo, que assumia um cliente por solicitação. A correção foi feita no gerador, e o run com
falha ficou no histórico.

---

## F7 · Workflow: como orquestrar um pipeline diário com retry e idempotência?

**Conceito.** DAG `ingest → bronze → silver → gold → quality → publish`.

- O **watermark** só avança depois do commit.
- Retry com limite, backoff com jitter e respeito ao `Retry-After`.
- Falha permanente (auth, schema) **não** entra em retry.

**Resposta (50 s).** "Agendo às 02:00 America/Sao_Paulo, que são 05:00 UTC, e cuido do horário de verão quando houver.
Cada tarefa tem timeout e retry limitado. Se o medallion falha depois dos retries, o commit do watermark fica
`UPSTREAM_FAILED` e sai alerta. Reexecutar a mesma data não duplica nada: a landing pula páginas já gravadas e a Bronze
não ganha linhas."

**Resultado medido.**

- **Workflows local:**
  - cenário A: `SUCCESS`;
  - cenário B: medallion `FAILED` após 2 tentativas, `commit_watermark=UPSTREAM_FAILED` e notificação enviada.
- **ADF local, S1 a S4:**
  - S1: sucesso após falha transitória do notebook;
  - S2: rerun idempotente, com 0 páginas e 0 linhas novas;
  - S3: Copy com falha permanente, alerta e watermark intacto;
  - S4: reconciliação adulterada bloqueia o watermark.
- **Real:** job Databricks com `max_retries=1`, `max_concurrent_runs=1` e timeout, disparado pelo ADF.

**Limite.** O agendamento local não é Lakeflow Jobs nem trigger ADF real. Na sessão real não foi criado trigger, de
propósito.

---

## F8 · ADF: quais atividades você usaria e quando?

**Conceito.**

- **Linked service:** a conexão.
- **Dataset:** a estrutura dos dados.
- **Integration Runtime:** onde a movimentação roda.
- **Pipeline:** o DAG.
- **Trigger:** o agendamento.
- **Activities:** as unidades de trabalho.

**Resposta (60 s).**

- **Lookup** para buscar o watermark ou a lista de fontes.
- **ForEach** com concorrência limitada.
- **Copy** para REST, SQL ou arquivos até a landing, porque é movimentação sem transformação.
- **Get Metadata** e **If Condition** como gate de "chegou dado?".
- **Execute Pipeline** para modularizar.
- **Databricks Notebook/Job** para as camadas Bronze, Silver e Gold.
- **Fail** para encerrar com contexto.

Credenciais ficam na Managed Identity e no Key Vault. Não duplico em Mapping Data Flow uma transformação que já está
em Spark.

**Código.**

- Local: [`adf/pl_credit_lakehouse.json`](../../../cloud360/data_engineering/adf/pl_credit_lakehouse.json) com o runner `adf_runner.py`.
- Real: [`azure_real/adf/pl_c360_medallion.json`](../../../cloud360/azure_real/adf/pl_c360_medallion.json).

**Resultado real.** O pipeline `pl_c360_medallion` deu **Succeeded** em 559,7 s:

- a atividade `DatabricksJob` levou 548,6 s, incluindo a subida do cluster;
- o `Fail` está ligado à dependência `Failed`;
- o parâmetro `rows` foi repassado até o notebook;
- a autenticação usa **MSI**, com Contributor só no escopo do workspace;
- o job deu 5/5 checks.

**Achado real.** A extensão `az datafactory` descartou o tipo `DatabricksJob` ao publicar. A solução foi publicar via
REST do ARM.

**Limite.** Copy com Integration Runtime e Self-hosted IR não foram exercitados em Azure real.

---

## F9 · Unity Catalog: o que ele resolve?

**Conceito.** Hierarquia `metastore → catálogo → schema → tabela/view/volume/função/modelo`, com nome de três níveis.
Inclui owner, grants (`USE CATALOG`, `USE SCHEMA`, `SELECT`), lineage, auditoria, tabelas managed e external, storage
credential e external location.

**Resposta (45 s).** "O Unity Catalog centraliza a governança do lakehouse. Dou `SELECT` a um grupo e nunca a uma
pessoa, separo managed de external, e o lineage mostra quem consome cada tabela. No Azure real, o workspace novo já
veio com metastore regional automático. Criei 4 tabelas managed `dbw_c360_delab.c360_{bronze,silver,gold}.*` e um
`GRANT SELECT … TO account users`, que confirmei no `SHOW GRANTS`."

**Resultado medido.**

- **Local, com mock do SDK sobre metadados Delta reais:**
  - 8/8 checks;
  - lacuna de steward detectada;
  - `PermissionError` vira aviso, nunca silêncio;
  - lineage da Gold chega até a fonte REST;
  - uma fixture negativa pegou 3 violações de menor privilégio;
  - mascaramento emulado.
- **Real:** metastore `metastore_azure_eastus` e grants verificados.

**Limite.**

- O mock local não prova enforcement.
- No Azure real não foram testados row filters, column masks nativos, UNDROP nem integração com Purview.

---

## F10 · Ingestão: batch, incremental, CDC e streaming

**Conceito.**

- **Incremental por watermark:** só lê o que mudou desde a última execução.
- **CDC:** ordenação por `seq`, tombstone para delete e deduplicação.
- **Streaming:** watermark de evento, checkpoint e MERGE idempotente.

**Resposta (50 s).** "Para replay sem duplicação, uso MERGE por chave de evento e checkpoint versionado. No streaming,
o watermark descarta o que chega tarde demais. Quando reprocesso tudo, o MERGE garante que não haverá duplicatas, mas
não garante as mesmas decisões sobre dado atrasado."

**Resultado medido.**

- 20 eventos além do watermark foram descartados. A métrica `numRowsDroppedByWatermark` contou **1**, porque conta
  linhas após a agregação parcial.
- No replay, a Silver foi de 410 para 430 linhas, que são os 430 IDs únicos, com **0 duplicatas**.
- Já o sink append-only foi de 460 para **920**, isto é, duplicou.

**Limite.** A fonte é de arquivos, não Kafka nem Event Hubs, porque o contêiner roda sem rede.

---

## F11 · RDD: quando usar?

**Conceito.** RDD é a API de baixo nível. Não passa pelo Catalyst, não tem pushdown e serializa as linhas entre JVM
e Python.

**Resposta (30 s).** "Quase nunca para dados tabulares. Uso só quando preciso de controle por partição que o DataFrame
não oferece, como `mapPartitions` com um recurso caro por partição. No serverless e no Spark Connect, o RDD pode nem
estar disponível."

**Resultado medido (1 milhão de linhas, mesmo resultado).** RDD com mediana quente de **6,48 s**, contra 0,72 s do
DataFrame (9×). O tempo de executor foi de 104 s contra 9,5 s, e o GC de 3,2 s contra 0,28 s.

---

## F12 · REST: como ingerir uma API paginada instável?

**Resposta (45 s).**

- Paginação por cursor, com retry só para 429 e 5xx.
- Backoff exponencial com jitter, respeitando o `Retry-After` e com teto.
- 401, 403 e 400 falham na hora, sem retry.
- Idempotência por página: página repetida é pulada.
- Retomada pelo último cursor gravado.
- Payload bruto vai para a landing com hash.
- Schema drift (número que chega como string, campo novo) é tratado na Silver, com contrato explícito.

**Resultado medido.** 105 requisições, 2 retries (1×429 e 1×500), 102 páginas gravadas, 1 página pulada por
idempotência e retomada a partir do cursor. Os testes de unidade cobrem o teto do backoff e a falha rápida em status
não retentável.

---

## F13 · Delta: como recuperar um DROP de tabela external versus um DELETE em tabela managed?

**Resposta (60 s).**

- **DROP de tabela external:** só o registro no catálogo some. Os dados e o `_delta_log` ficam. Recrio com
  `CREATE TABLE … USING DELTA LOCATION`, confiro schema, owner e grants, e o RPO é 0.
- **DELETE em tabela managed:** a tabela continua e ganha uma versão nova. Uso `DESCRIBE HISTORY`, conto com
  `VERSION AS OF` e escolho entre dois caminhos:
  - **RESTORE**, que é rápido mas perde o que entrou depois;
  - **MERGE cirúrgico** reinserindo só as linhas apagadas, que tem RPO 0.
- **DROP de tabela managed no Unity Catalog:** `UNDROP` dentro do prazo.
- **VACUUM:** nunca durante um incidente.

**Resultado medido (local).**

| Incidente | Resultado |
|---|---|
| A, DROP external | RTO de 0,67 s, RPO 0, histórico preservado |
| B, DROP managed | Irrecuperável só com o Delta; no mundo real a saída é soft delete do ADLS, backup ou UNDROP |
| C, DELETE indevido de 145.938 linhas | **MERGE cirúrgico:** RTO de 8,3 s, 0 commits perdidos. **RESTORE:** RTO de 12,4 s, mas perdeu as 500 linhas boas gravadas depois. |
| D, VACUUM | Time travel falhou como esperado. Armadilha: `count()` ainda responde 5.000 porque vem das estatísticas do log. |
| E, shallow clone | Suportado |

**Resultado real (Azure Databricks, DBR 18).** O DELETE indevido levou de 63.177 para 15.798 linhas; `VERSION AS OF`
e `RESTORE` devolveram 63.177.

**Achado real.** A auto-compactação (`OPTIMIZE auto`) fez commit no meio do DML e gerou `DELTA_CONCURRENT_WRITE`. Em
tabela managed do UC, desligar na sessão **não basta**: é a propriedade da tabela que manda. A solução foi a
propriedade desligada mais retry idempotente com limite.

---

## F14 · Formatos: Parquet, ORC, Avro, JSON, CSV e Delta

**Conceito.**

- Parquet e ORC são colunares: projeção, compressão e estatísticas.
- Avro é orientado a registro: eventos, com schema de escrita e de leitura.
- JSON serve para landing e intercâmbio; CSV, para legado.
- **Delta é uma camada transacional sobre Parquet + `_delta_log`**: ACID, MERGE, time travel e evolução de schema.

**Resultado medido (1 milhão de linhas).**

| Formato | Tamanho vs CSV | Escrita (s) | Scan completo (s) | Filtro (s) | Preserva schema |
|---|---|---|---|---|---|
| CSV | 1,00 | 1,32 | 0,53 | 0,65 | não |
| JSON | 2,06 | 1,03 | 1,57 | 1,19 | não |
| Parquet snappy | 0,455 | 0,73 | 0,22 | 0,16 | sim |
| Parquet zstd | 0,296 | 0,85 | 0,14 | 0,14 | sim |
| ORC | **0,274** | 1,62 | **0,12** | 0,16 | sim |
| Avro | 0,42 | 1,53 | 0,69 | 0,34 | sim |
| Delta | 0,455 | 3,94 | 0,51 | 0,46 | sim |

- O Delta escreve mais devagar porque grava o log transacional. O que você compra com isso é ACID.
- Escrever 64 arquivos num volume nomeado levou 2,9 s; num bind mount do Windows, 18,0 s. A localidade de I/O importa.

**Limite.** Formato menor não é sempre mais rápido. Os números dependem de codec, engine e layout.

---

## Exercícios (sem resposta aqui · gabarito separado)

1. Escreva o filtro da F5 para timestamps móveis `[agora − 30d, agora)` e explique por que muda em relação à janela de calendário.
2. Um job tem uma tarefa de 8 s e 47 de 0,2 s. Diga o que é, como confirmar na Spark UI e duas correções em ordem.
3. Por que `count()` depois de um `VACUUM` não prova que o time travel ainda funciona?
4. Dê a partition key e o índice para: "listar documentos pendentes de um tenant ordenados por data".
5. O replay de um stream dobrou as linhas no destino append-only. Qual a correção de desenho?
6. Escreva o comando `--force-with-lease` para restaurar a main de `bad` para `good`. Em que caso ele deve falhar?
7. Quando usar Copy Activity em vez de Databricks Notebook no ADF? E Mapping Data Flow?
8. Seu MERGE no Databricks falhou com `DELTA_CONCURRENT_WRITE` e ninguém mais escreve na tabela. O que aconteceu?
9. Calcule por que 100 mil sorteios com reposição em 10⁹ IDs produzem colisões. Quantas são esperadas?
10. Converta para UTC o agendamento diário às 02:00 de São Paulo e diga o que muda se houver horário de verão.

---

## 30 perguntas de seguimento (treino oral)

1. Por que o cache pode piorar um job?
2. Qual a diferença entre `repartition` e `coalesce`?
3. Por que não coletar no driver?
4. Como recuperar um DROP de tabela external e um DELETE em tabela managed?
5. Como provar replay sem duplicação?
6. Quando usar Copy e quando usar Notebook ou Data Flow?
7. Quando usar RDD?
8. O que é partition key e como escolher?
9. Como garantir que a branch restaurada é a correta?
10. O que o AQE faz exatamente, e quando ele **não** aplica o skew join?
11. Broadcast join: qual o risco?
12. O que é spill e como ele aparece nas métricas?
13. Narrow versus wide transformation: dê um exemplo de cada.
14. O que é lazy evaluation e qual ação dispara o job?
15. Catalyst: o que acontece entre o plano lógico e o físico?
16. Por que usar Decimal para dinheiro?
17. Watermark de streaming versus watermark de ingestão incremental.
18. Como um evento atrasado de CDC não sobrescreve estado novo?
19. Schema evolution: quando aceitar e quando quarentenar?
20. Managed versus external no Unity Catalog: o que muda num DROP?
21. Como o ADF autentica no Databricks sem token?
22. O que acontece com consumidores streaming depois de um RESTORE?
23. RTO e RPO: dê números de um incidente que você mediu.
24. Hot partition: como detectar e mitigar?
25. Cosmos DB: o que é um point read e por que é barato?
26. Por que o reflog não é garantia de recuperação?
27. Revert ou reset: quando usar cada um?
28. Como você mede um benchmark de forma justa (frio, quente, réplicas)?
29. ZORDER versus liquid clustering: o que você pode afirmar sem ter testado?
30. O que não foi provado no seu laboratório e como você provaria?

---

## Roteiro de demonstração (8 minutos)

| Tempo | O que mostrar | Onde |
|---|---|---|
| 0:00–0:45 | O problema: crédito fictício, fontes REST/CDC/arquivos, contrato e honestidade de níveis | README do lab |
| 0:45–2:00 | Medalhão: landing → bronze → silver (CDC) → gold, reconciliação 99.500 = oráculo | Dashboard, seção DE Lab; notebook 03 |
| 2:00–3:00 | Filtro de 30 dias: plano com `PartitionFilters`/`PushedFilters`, 30/91 partições, bordas | notebook 02 |
| 3:00–4:15 | Performance: broadcast contra SMJ em 5 mi (1,55 vs 3,87 s), AQE, cache que não ajudou | notebooks 04 e 05 |
| 4:15–5:15 | Recuperação Delta: MERGE cirúrgico contra RESTORE, armadilha do VACUUM | notebook 07 |
| 5:15–6:45 | **Azure real:** ADF → Databricks por MSI, Unity Catalog com grants, achado da auto-compactação, custo de centavos, ambiente destruído e verificado | Dashboard, bloco "Sessão Azure real"; AZURE_REAL_SESSION |
| 6:45–7:30 | Git DR: force push recuperado pelo reflog, lease recusado | notebook 10 |
| 7:30–8:00 | Limites e próximo passo: o que não provei e como provaria | este guia |

---

## Glossário

| Termo | Definição curta |
|---|---|
| Driver | Processo que planeja o job e coordena as tarefas. `collect()` traz os dados para ele. |
| Executor | Processo que executa as tarefas nas partições |
| Shuffle | Redistribuição de dados entre partições (rede/disco). É o custo dominante em joins e agregações. |
| Skew | Distribuição desigual: uma partição muito maior que as outras |
| Spill | Dados que não cabem na memória da tarefa e vão para disco |
| AQE | Adaptive Query Execution: reotimiza em tempo de execução (coalesce, skew join, troca de estratégia de join) |
| Catalyst | Otimizador do Spark SQL: plano lógico → otimizado → físico |
| Lineage | Rastro de origem e destino de cada dado ou tabela |
| CDC | Change Data Capture: eventos de insert, update e delete de uma fonte |
| Watermark | Limite de atraso aceito (streaming) ou marca do último ponto processado (incremental) |
| Idempotência | Reexecutar produz o mesmo estado, sem duplicar |
| ACID | Atomicidade, consistência, isolamento e durabilidade das transações |
| RTO / RPO | Tempo para recuperar / quantidade de dados que se aceita perder |
| Lease | No `--force-with-lease`: só sobrescreve se o remoto ainda estiver no SHA esperado |

---

## Matriz de rastreabilidade (pergunta → resposta → código → teste → evidência → status → limite)

| Pergunta | Ficha | Código | Teste | Evidência | Status | Limite |
|---|---|---|---|---|---|---|
| NoSQL | F1 | `data_engineering/nosql.py` | `test_de_lab.NoSqlPartitionKeyTest` | etapa `nosql_access_patterns_two_layouts` | PASS (OSS_EQUIVALENT) | sem RU/Cosmos |
| Dois pandas | F2 | `jobs/pandas_apis.py` | prova | etapa `spark_pandas_pandas_on_spark_rdd` | PASS | 4 núcleos |
| Git | F3 | `data_engineering/git_dr.py` | `test_git_dr` | etapa `git_disaster_recovery` | PASS | sandbox local |
| Performance Spark | F4 | `jobs/performance.py` | prova | etapas `spark_performance_*`, `spark_spill_1g_driver` | PASS | sem Photon |
| Filtro | F5 | `jobs/filter_sql.py`; `azure_real/databricks/c360_medallion_uc.py` | prova + job real | `spark_filter_sql_explain`; `azure_real_2026_12_09` | PASS local e **REAL** | — |
| Medalhão | F6 | `jobs/medallion.py`, `sources.py`, `reconcile.py` | `test_de_lab.SourcesTest` | `adf_pipeline_S1_S4_medallion`, `gold_vs_oracle` | PASS | dados sintéticos |
| Workflow | F7 | `workflow_local.py`, `bundle/` | prova | `databricks_workflow_local_A_B` | PASS (SEMANTIC_EQUIVALENT) | sem Lakeflow real |
| Atividades ADF | F8 | `adf_runner.py`, `adf/`, `azure_real/adf/` | `test_adf_runner` (13 testes) | `adf_pipeline_*`; `azure_real_2026_12_09` | PASS local e **REAL** | sem Copy/IR real |
| Unity Catalog | F9 | `uc_governance.py`; job real | prova + job real | `unity_catalog_governance`; `azure_real_2026_12_09` | PASS (mock) e **REAL** (grants) | sem masks/UNDROP |
| Ingestão | F10 | `rest_ingest.py`, `jobs/streaming.py` | `test_de_lab.RestIngestTest` | `structured_streaming_watermark_merge` | PASS | sem broker |
| RDD | F11 | `jobs/pandas_apis.py` | prova | `spark_pandas_pandas_on_spark_rdd` | PASS | — |
| REST | F12 | `rest_ingest.py` | `test_de_lab.RestIngestTest` | `sources_rest_cdc_build` | PASS | mock local |
| Recuperação Delta | F13 | `jobs/delta_recovery.py`; job real | prova + job real | `delta_time_travel_restore_vacuum`; `azure_real_2026_12_09` | PASS local e **REAL** | UNDROP só documentado |
| Formatos | F14 | `jobs/formats.py` | prova | `spark_formats_benchmark` | PASS | uma máquina |
