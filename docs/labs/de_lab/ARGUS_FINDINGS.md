# Achados no Argus (pin `beffdbb`) · documentados, não corrigidos

O Argus é o dono dos pipelines de engenharia de dados (adendo §1). Esta fase não alterou o repositório. Os três
achados abaixo foram conferidos no clone local em `beffdbbdadc3a54d494bbf20ee8f0e471299d33c`, com a árvore de
trabalho limpa, em 09/12/2026. Cada um traz a correção sugerida para o dono decidir.

| # | Achado | Onde | Evidência | Correção sugerida |
|---|---|---|---|---|
| A1 | `cloud/azure/README.md` diz que ADLS Gen2, Data Factory, Event Hubs, Azure Databricks, Key Vault, Entra ID, Azure Monitor e Azure OpenAI são "real, provisioned via Terraform, and actually deployed". O README principal (linhas 20 e 30) diz que o deploy em nuvem real ainda não foi feito e que o workspace Databricks real não foi exercitado. A linha 727 descreve o bundle como "escritos, não implantados". | `cloud/azure/README.md:3` contra `README.md:20,30,727` | Nenhum estado de Terraform, ID de recurso, fatura ou log de execução no repositório sustenta a afirmação do README do Azure. | Reescrever `cloud/azure/README.md:3` como "blueprint em Terraform, não aplicado" até existir prova de deploy. |
| A2 | O caminho `ingestion/api/` citado pelo adendo não existe. `ingestion/` contém só `cdc/`, `olist/` e `README.md`. | `ingestion/` | `Test-Path ingestion/api` → `False` | O Master criou a proposta `cloud360/data_engineering/adf/pl_credit_lakehouse.json` com o runner local `adf_runner.py`, que dá equivalência semântica parcial. Se o dono quiser, ela vira `ingestion/api/` no Argus. |
| A3 | `databricks/databricks.yml` usa `host: ${DATABRICKS_HOST}` em dois targets. Campos de autenticação do bundle não aceitam interpolação. A substituição de bundle só reconhece referências como `${var.*}`, `${bundle.*}` e `${workspace.*}`, não variáveis de ambiente. | `databricks/databricks.yml` | Comportamento documentado do Databricks CLI. Não foi reproduzido aqui porque não há CLI autenticado nem workspace autorizado. | Omitir `workspace.host` e deixar o CLI ler `DATABRICKS_HOST` ou um perfil. Isso já é feito no bundle do Master (`cloud360/data_engineering/bundle/databricks.yml`). |

Também continuam valendo as observações anteriores do adendo: o `UnityCatalogProvider` foi testado com cliente
falso, nunca contra um workspace, e o advisor de otimização (`migration/teradata/optimization.py`) é heurístico, não
benchmark. O benchmark real desta fase está em [DE_REPORT.md](DE_REPORT.md).
