# PR-12 · Demo local Customer360

Na raiz do projeto, use Python 3.10 com PyArrow e mantenha disponíveis
o Parquet Bronze e o diário SQLite privados do PR-06.

```powershell
py -3.10 -B -m cloud360.customer360
```

Abra a URL de loopback impressa pelo comando. A página mostra as compras,
o valor na unidade do evento de origem e os dias ativos do cliente sintético.
O link para o JSON abre `GET /customer/{id}/insights?tenant_id={tenant}`.
Use `--port` para fixar a porta e `Ctrl+C` para encerrar.

O replay verifica os hashes do Bronze e do diário antes de recalcular
Silver e Gold. O snapshot SQLite temporário usa chave primária por tenant
e evento. A reconciliação agrupa os registros SQL por tenant e dia UTC.
A consulta de insights usa parâmetros para tenant e cliente e retorna
o valor inteiro em unidades mínimas como texto. Tenant ou cliente
desconhecido recebe 404. Tenant ausente ou inválido recebe 400.
O servidor opera em loopback com dados sintéticos.

```powershell
py -3.10 -B -m cloud360.customer360 --check
```

A opção de prova inicia o mesmo servidor, valida o JSON e a página por HTTP
e encerra. O SHA-256 do relatório fica no [índice de evidências](../../evidence/cloud360/index.json).
Esta demo reprocessa o Bronze indexado. Para repetir a prova com o broker,
use o [runbook PR-06](CUSTOMER_ACTIVITY.md).
