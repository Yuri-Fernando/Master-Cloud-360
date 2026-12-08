# Dashboard de leitura local · PR-05 e PR-08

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
| Compras Gold históricas, totais e proveniência | `GET /api/v1/data/activity/gold` |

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

## Gold RetentIQ

Com PyArrow 22.0.0 disponível no Python 3.10 usado no
[pipeline Silver e Gold](ACTIVITY_MEDALLION.md), inicie o painel sem
a opção que omite os pacotes instalados.

```powershell
py -3.10 -m cloud360.dashboard --port 8765
Invoke-RestMethod 'http://127.0.0.1:8765/api/v1/data/activity/gold'
```

Execute a consulta em outro terminal, com o painel em execução. A API lê
a execução Gold mais recente registrada no índice. Confere a relação com
o Bronze, o relatório de execução, o SHA-256 e o esquema do Parquet e
reconcilia as contagens e os valores. O arquivo lido tem o mesmo limite
de 2 MiB dos artefatos de leitura do painel.

A seção mostra uma linha por tenant e dia UTC, com compras, clientes
únicos naquele grupo e valor na unidade do evento de origem. O fixture
segue sem código de moeda. A API transmite o valor em unidades mínimas
como texto para preservar a precisão.

`HISTORICAL` indica que a leitura da evidência passou. Os estados
`NO_EVIDENCE`, `EVIDENCE_MISSING`, `EVIDENCE_INVALID` e
`DEPENDENCY_UNAVAILABLE` mantêm os campos de métricas vazios. As consultas
do catálogo e do inventário também funcionam com a inicialização sem PyArrow.

## Topologia e imagens (PR-33)

A seção **Topologia** desenha em SVG o grafo de `/api/v1/platform/topology`.
Cada coluna é um nível de dependência: a primeira tem os módulos que não
dependem de nenhum outro, e cada coluna seguinte depende das anteriores. A cor
segue o estado da prova, com uma legenda que traz a contagem por estado. Passe
o cursor sobre um módulo para ver a camada, o estado e as dependências. O
desenho usa só classes CSS, então a Content Security Policy do painel continua
sem `unsafe-inline`.

A seção **Imagens** mostra o scan do PR-32 (veja
[scan de imagens](IMAGE_SCAN.md)). Ela traz uma linha por imagem com o sistema,
as críticas com correção, as altas e a recomendação. Também mostra a data do
banco de vulnerabilidades e as imagens com cobertura reduzida.

A rodada de navegador `cloud360-pr16-ui-50cd336cdc6d`, em `3fca938` com a
árvore limpa, passou em desktop e celular. Ela encontrou os 44 módulos
desenhados e 17 imagens listadas, sem erro de console ou de requisição e sem
rolagem horizontal da página. O grafo rola dentro do próprio painel.


## Nuvens (kits de deploy)

A seção **Nuvens** abre o painel. Ela mostra o que as provas de deploy deixaram no ar: emulador local
e nuvem real lado a lado para AWS, Google Cloud, Azure e Oracle, com um seletor de conta. Veja
[kits de deploy e seção Nuvens](CLOUD_DEPLOY_KITS.md).
