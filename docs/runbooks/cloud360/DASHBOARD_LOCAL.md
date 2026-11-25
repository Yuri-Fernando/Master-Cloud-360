# PR-05 · Dashboard de leitura local

A interface consulta o catálogo normalizado e o inventário produzido
pelos runs Floci anteriores. A raiz do painel carrega do mesmo servidor
HTTP que atende a API. Python 3.10 é suficiente para a execução.

```powershell
py -3.10 -S -m cloud360.dashboard --port 8765
```

Abra `http://127.0.0.1:8765/`. Use `--port 0` para escolher uma
porta livre e consultar a URL impressa no terminal. Encerre com
`Ctrl+C`. O servidor aceita o Host IPv4 de loopback da URL exibida.

## Consultas

| Operação | Caminho |
| --- | --- |
| Proveniência, contagens e disponibilidade por provedor | `GET /api/v1/overview` |
| Serviços, filtro e paginação | `GET /api/v1/catalog/services?provider=gcp&verified=1&q=pub%2Fsub&page=1&limit=12` |
| Capacidades e relações revisadas | `GET /api/v1/catalog/capabilities` |
| Observações do inventário por fase | `GET /api/v1/inventory?provider=gcp&stage=after` |

Os filtros de provedor aceitam `aws`, `azure`, `gcp` e `oci`.
O inventário aceita `before`, `visible` e `after`. Cada snapshot
carrega o ID da execução e o estado do teardown. Tipos sem observações
disponíveis aparecem com estado próprio. O dashboard mostra as
operações vinculadas a uma prova local e oferece filtros de pesquisa e
paginação.

Um catálogo v2 válido e importado tem precedência. Se ele estiver
ausente, incompleto ou rejeitado, a prévia v1 pode aparecer com o rótulo
de origem. A API confere o SHA-256 da prévia e dos snapshots do inventário
no índice versionado do PR-04. O endpoint de consulta deixa os artefatos
completos no workspace privado e devolve apenas os campos de leitura.

Para gerar a prévia ou importar o catálogo, use o
[runbook do PR-04](CATALOG_INVENTORY.md). Para testar o servidor use
`py -3.10 -S -m unittest discover -s cloud360/tests -v`.

As provas HTTP e de navegador, com digests e capturas locais, ficam no
[índice de evidências](../../evidence/cloud360/index.json).
