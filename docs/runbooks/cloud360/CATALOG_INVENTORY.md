# PR-04 · Catálogo e inventário local

A prévia histórica cruza o seed v1 com a matriz de capacidades e as provas
locais dos PRs 02 e 03. Cada serviço, capacidade e recurso observado
tem uma representação própria. A carga canônica espera o arquivo v2
declarado no manifesto do handoff.

```powershell
py -3.10 -S -m cloud360.catalog preview
py -3.10 -S -m cloud360.catalog list --preview --verified
py -3.10 -S -m cloud360.catalog list --preview --provider gcp
py -3.10 -S -m cloud360.catalog import
```

A prévia fica em `_private/cloud360/catalog/preview-v1.json`. O import
canônico exige o arquivo v2 no inbox, SHA-256 compatível com o manifesto
e as chaves e contagens catalogadas. A ausência retorna código 2. A
consulta canônica padrão usa `_private/cloud360/catalog/catalog-v2.json`
após a primeira carga.

Os quatro relacionamentos revisados conectam os três serviços de storage
a `CLOUD-001` e Pub/Sub a `CLOUD-014`. O status de data plane exige
o artefato local original, SHA-256 igual ao do índice, digest de execução,
teardown e PASS em cada operação exigida. A aprovação se aplica às
operações registradas no campo `evidence.verified_operations`.

## Descoberta em execução controlada

Prepare o ambiente virtual para os SDKs e mantenha o Docker Linux ativo.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r cloud360/requirements-storage.txt -r cloud360/requirements-gcp.txt
.\.venv\Scripts\python.exe -m cloud360.sandbox --provider both --inventory --pull
.\.venv\Scripts\python.exe -m cloud360.sandbox --provider gcp --inventory --pull
py -3.10 -S -m cloud360.inventory --provider gcp
```

Em Linux, use `python3.10` e `.venv/bin/python`. O inventário chama
listagens SDK no loopback do run. O fixture existente controla a criação
e a exclusão em separado. O observador registra o estado inicial, a presença
do recurso, o resultado de uma segunda descoberta, o diff por ID e a
volta ao estado inicial. Uma falha de descoberta registra `STALE`
junto ao último ponto observado.

A coleta abrange buckets S3 e GCS, containers Azure Blob e tópicos e
assinaturas no Pub/Sub. Os snapshots ficam em
`_private/cloud360/evidence/pr04/`. Cada run identifica a conexão efêmera.
Uma observação feita antes do teardown permanece como evidência histórica.
Confira [evidências e hashes](../../evidence/cloud360/index.json).
