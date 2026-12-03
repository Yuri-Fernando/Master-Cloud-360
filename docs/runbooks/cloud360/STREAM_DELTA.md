# PR-18 · Stream integrado: Redpanda → Argus → Spark/Delta → Customer360

Caminho de dados local de ponta a ponta, com eventos sintéticos. Custo em nuvem
real: R$ 0. O Redpanda escuta só em `127.0.0.1:19092`, o Spark roda sem rede e a
Customer360 serve em loopback.

```
produtor (chave tenant:cliente) → Redpanda, 3 partições
  → consumidor (atribuição explícita, offsets no grupo)
  → Inbox Argus (SQLite, idempotente, quarentena)   → commit do offset
  → Bronze Parquet (funções Bronze fixadas do Argus)
  → Spark 3.5.3 + Delta 3.2.1 (argus-spark-delta:3.5, --network none)
      Silver: MERGE por (tenant_id, event_id) + quarentena de regras
      Gold:   agregado por tenant e dia, recalculado do Silver
  → reconciliação com o medallion PyArrow
  → Customer360 (snapshot SQLite + HTTP loopback)
```

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_activity_stream cloud360.tests.test_customer_activity
py -3.10 -B -m cloud360.activity_stream_proof
```

A prova sobe só o serviço `redpanda` do perfil `data`, cria um tópico próprio da
execução e remove o tópico e o container no final. Os arquivos de trabalho
(inbox, Bronze, tabelas Delta, exportações) ficam em
`D:/Claude Temp/staging/cloud360-stream/<run>`. O relatório fica em
`_private/cloud360/evidence/pr18/`.

Requisitos: imagem `argus-spark-delta:3.5`, construída no ArgusAI por
`migration/docker/Dockerfile.spark-delta`. Os JARs do Delta já vêm no cache
ivy da imagem, então o job não precisa de rede. Também é preciso ter
`kafka-python` no Python 3.10 canônico.

## Cenários verificados

| Cenário | O que se espera |
| --- | --- |
| Lote 1: 1.500 compras + 3 eventos válidos no contrato e inválidos no Silver + 34 de ruído | 1.537 mensagens nas 3 partições |
| Consumidor cai depois de gravar 200 mensagens, sem commit | Lag continua 1.537 |
| Novo consumidor retoma do offset confirmado | As 200 voltam como `duplicate`; nada é aceito duas vezes; lag 0 |
| Ruído no stream | 30 republicações viram `duplicate`; conflito de identidade, schema `v2`, JSON quebrado e mensagem > 64 KiB vão para a quarentena |
| Regras do Silver no Spark | `login`, valor com 3 casas e compra sem `order_id` vão para a quarentena Delta com o motivo |
| Schema enforcement | Gravar o Silver com coluna extra é recusado (`AnalysisException`) |
| Replay do lote 1 | MERGE insere 0; Gold idêntico; nenhuma chave duplicada |
| Lote 2 (dia tardio + dia novo) pelo mesmo grupo | Consome só as 500 novas; MERGE insere 500; Gold com 3 dias |
| Time travel | Versão 0 do Silver tem as 1.500 linhas do primeiro lote |
| Reconciliação | Gold Delta = Gold PyArrow; Silver Delta = Silver PyArrow linha a linha (2.000) |
| Customer360 | Snapshot construído do Silver Delta; JSON, HTML, HEAD, 404 de tenant, 400 e 405 conferidos por HTTP |

## Resultado

18/18 PASS em `2d4abbb`, árvore limpa (run `8a0a38e2e9f1`). As métricas do inbox
depois do lote 1: 1.503 aceitos, 230 duplicados (200 da queda + 30
republicações) e 1 de cada motivo de quarentena.

## Decisões e limites

- **Lote transacional antes do offset.** Cada poll é gravado numa única
  transação SQLite, e só depois o offset é confirmado. Se o processo cair antes
  do commit do banco, nada fica gravado e o lote é entregue de novo
  (at-least-once com deduplicação no inbox). O commit por mensagem custava
  cerca de 130 ms de fsync no disco de staging.
- **Atribuição explícita de partições.** Com inscrição no grupo, o membro que
  caiu sem sair segurava uma partição até o session timeout, e o resultado
  dependia do tempo do rebalance. Os offsets continuam guardados no grupo.
- **A ordem por partição define quem chega primeiro.** O conflito de identidade
  usa a mesma chave do evento original. Com outra chave, ele poderia ser
  processado antes do original e inverter o resultado.
- Um MERGE que não muda nada não cria versão Delta. Por isso o replay mostra o
  Silver ainda na versão 0.
- O Spark roda em `local[2]` dentro de um container. A prova cobre a semântica
  do MERGE, da quarentena e da reconciliação, não o desempenho de um cluster.
- O Redpanda roda com um nó e fator de replicação 1. A prova não cobre falha
  de broker.
