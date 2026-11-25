# PR-07 · Atividade de cliente em Silver e Gold

A etapa transforma o Parquet Bronze sintético do PR-06. A referência no
índice, os hashes de entrada e o diário SQLite são validados antes de
processar a compra.

Em um Python 3.10 com PyArrow 22.0.0 disponível, execute na raiz do
AWS-Project.

~~~powershell
py -3.10 -m cloud360.activity_medallion
~~~

A opção `--run-id` exige o ID exato do Bronze indexado. Cada execução
grava `run.json`, `silver/customer_activity_v1.parquet` e
`gold/customer_activity_daily.parquet` em um diretório de execução em
`_private/cloud360/evidence/pr07/`. A etapa publica os resultados
depois de reler ambos os Parquets e conferir a reconciliação.

| Camada | Grão e resultado |
| --- | --- |
| Silver | Uma compra por tenant e evento, com horário UTC, dia UTC e valor inteiro em unidade mínima |
| Gold | Um agregado por tenant e dia UTC, com quantidade de compras, clientes únicos e soma do valor |

O pipeline cobre os eventos sintéticos de compra do laboratório. A unidade
mínima corresponde a dois dígitos decimais do valor de origem. O fixture
segue sem código de moeda. O processamento usa PyArrow em arquivos locais.
Os resultados estão no [índice de evidências](../../evidence/cloud360/index.json).
