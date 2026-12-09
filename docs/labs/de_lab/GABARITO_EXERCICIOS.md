# Gabarito · exercícios do estudo Azure/Databricks

Tente resolver antes de ler. Os exercícios estão em [ESTUDO_DE_AZURE_DATABRICKS.md](ESTUDO_DE_AZURE_DATABRICKS.md).

**1. Janela móvel.**

```python
now = F.current_timestamp()
tx.where((F.col("amount") > F.lit(1000).cast("decimal(18,2)")) & (F.col("status") == "APPROVED")
         & (F.col("txn_ts") >= now - F.expr("INTERVAL 30 DAYS")) & (F.col("txn_ts") < now))
```

A janela de calendário compara **datas de negócio em BRT** (30 datas inteiras, inclusiva). A janela móvel compara
**instantes** (meio-aberta, `[agora−30d, agora)`), e o resultado muda a cada execução. Para reprodutibilidade, fixe
`now` como parâmetro. A janela móvel não permite partition pruning por data de negócio, a menos que exista uma coluna
derivada.

**2. Uma tarefa de 8 s e 47 de 0,2 s.** É **skew**. Para confirmar, olhe na aba Stages da Spark UI o máximo contra a
mediana de duração e o shuffle read por tarefa. Correções, em ordem:

1. AQE com `skewJoin.enabled`, se for um join sort-merge;
2. broadcast da dimensão, se ela for pequena;
3. salting da chave quente, com reagregação, só se as anteriores não resolverem.

No laboratório, o salting **aumentou** o shuffle para 93 MB em 5 milhões de linhas.

**3. `count()` depois do VACUUM.** O Delta responde `count()` pelas **estatísticas do `_delta_log`**, sem ler os
arquivos de dados. A versão antiga continua listada no log, mas os arquivos Parquet que ela referencia foram apagados.
Por isso `VERSION AS OF 0` falha ao **ler** os dados (no lab: `Py4JJavaError`), enquanto `count()` "funciona". Para
provar a recuperação, leia as linhas e compare checksums.

**4. Fila de pendentes por tenant ordenada por data.** Use partition key hierárquica `tenant_id + customer_id` para os
acessos por cliente, mais um índice composto `(tenant_id, status, created_at)`. Se a fila for o acesso dominante, use
um contêiner ou tabela separada com chave `tenant_id + bucket` para espalhar o tenant quente. No laboratório, AP3 no
layout particionado teve p95 de 0,346 ms contra 3,47 ms no jsonb+GIN.

**5. Replay duplicou no destino append-only.** O append não é idempotente. Troque por **MERGE por chave de evento**
(`event_id`) no destino, ou use `foreachBatch` com MERGE e checkpoint versionado. No lab, o append foi de 460 para 920
linhas, enquanto a Silver com MERGE foi de 410 para 430, igual aos IDs únicos, com 0 duplicatas.

**6. Restaurar a main com lease.**

```bash
git branch rescue/good <good>; git branch rescue/bad <bad>
git push --force-with-lease=refs/heads/main:<bad> origin <good>:refs/heads/main
```

Ele **deve falhar** se o remoto não estiver mais em `<bad>`, isto é, se alguém tiver feito push depois do incidente.
Assim você não apaga o trabalho de outra pessoa. Execute só no laboratório ou com autorização da equipe.

**7. Copy ou Notebook ou Data Flow.**

- **Copy:** mover dados sem transformação relevante (REST, SQL ou arquivo até a landing), com escala por DIU e sem cluster Spark.
- **Notebook/Job do Databricks:** transformação complexa, MERGE de CDC, Delta, features.
- **Mapping Data Flow:** transformação visual quando a equipe não mantém código Spark. Não duplique em Data Flow o que já existe em Spark.

**8. `DELTA_CONCURRENT_WRITE` sem outro escritor.** Foi a manutenção automática do próprio Databricks. Depois do DML,
a **auto-compactação** (`OPTIMIZE` com `auto=true`, no histórico da tabela) fez commit entre a leitura e a escrita da
sua operação. Em tabela managed do UC no DBR 18, a configuração de sessão não basta. Corrija com:

- `ALTER TABLE … SET TBLPROPERTIES ('delta.autoOptimize.autoCompact'='false')` nas tabelas de DML sequencial;
- **retry idempotente com limite**.

Foi exatamente o que aconteceu na sessão Azure real.

**9. Colisões no aniversário.** Número esperado de pares colidindo ≈ n²/(2N) = (10⁵)² / (2·10⁹) = **5**. No
laboratório foram 7 IDs reatribuídos, dentro da variação esperada. Com 3.000 linhas, o esperado é 0,0045, por isso a
escala rápida nunca mostrou o problema.

**10. 02:00 em São Paulo.** Sem horário de verão (UTC−3), são **05:00 UTC**. Com horário de verão (UTC−2), seriam
04:00 UTC. Por isso configure o trigger com o **fuso nomeado** (`America/Sao_Paulo`), nunca com um offset fixo. A
prova local confere `trigger_0200_brt_is_0500_utc`.
