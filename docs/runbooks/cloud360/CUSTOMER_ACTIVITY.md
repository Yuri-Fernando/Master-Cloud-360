# PR-06 · RetentIQ → Argus Bronze

O run usa a implementação `InMemoryBus` do RetentIQ para emitir um
`order.created` sintético. A ponte valida o evento no schema do RetentIQ, mapeia
`occurred_at` para `event_time` e entrega uma atividade `purchase` no
contrato `customer_activity.v1`. O transporte entre produtor e consumidor
é Pub/Sub no Floci GCP, via gRPC em loopback.

O consumidor confirma a entrega depois de gravar a aceitação ou a quarentena
em SQLite. A chave `tenant_id + event_id` identifica uma atividade. A
reentrega do mesmo conteúdo mantém uma única linha. Uma mudança de payload
para a mesma identidade preserva o primeiro evento e registra a divergência.
A quarentena guarda o SHA-256 e o motivo. O teste publica uma versão de
schema desconhecida e confere a rejeição.

O exportador usa as funções Bronze do Argus para incluir os metadados
`_ingested_at` e `_source_system` e gravar o Parquet. O round-trip
reconstrói o evento a partir das colunas e de `payload_json`.

## Executar localmente

Use Python 3.10, Node e o engine Linux do Docker. O runner lê os commits
fixados em `ecosystem/repos.json` nos checkouts irmãos `RetentIQ` e
`ArgusAI`. Cada arquivo executado tem um SHA-256 revisado. Os módulos
são preparados em uma pasta temporária de execução.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r cloud360/requirements-activity.txt
.\.venv\Scripts\python.exe -m cloud360.sandbox --provider gcp --customer-activity --pull
py -3.10 -S -m unittest discover -s cloud360/tests -v
```

Em Linux, use `python3.10` e `.venv/bin/python`. Omita `--pull` para usar
a imagem já disponível. A opção `--customer-activity` seleciona apenas o
perfil `gcp` e usa um tópico e uma assinatura próprios do run.

A prova cobre os componentes fixados do RetentIQ e do Argus, um broker real
emulado e uma camada Bronze Parquet local. A jornada das aplicações
completas, a DLQ gerenciada e as camadas Silver/Gold ficam fora desta fatia.
Os arquivos SQLite e Parquet do fixture e o relatório permanecem em
`_private/cloud360/evidence/pr06/`. O runner verifica a remoção dos
recursos Pub/Sub e do projeto Compose. [Índice de evidências](../../evidence/cloud360/index.json)
