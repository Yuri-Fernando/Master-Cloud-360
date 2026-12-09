# Runbook · replicar a sessão Azure real do DE Lab

Este runbook recria do zero o que a [sessão de 09/12/2026](AZURE_REAL_SESSION.md) provou em Azure real:

- Azure Databricks Premium com Unity Catalog;
- medallion com MERGE de CDC, filtro de 30 dias e recuperação Delta;
- Azure Data Factory disparando o job pela Managed Identity.

Tudo está em [`cloud360/azure_real/`](../../../cloud360/azure_real/). Os dados são sintéticos e gerados dentro do Spark.

## Pré-requisitos

- Azure CLI com `az login` numa assinatura **com crédito e spending limit ligado**. A ferramenta se recusa a rodar
  sem isso, a menos que se passe `--allow-paid` com orçamento aprovado.
- Python 3.10 da máquina (`py -3.10`). Não precisa de SDK: só `az` e REST.
- Quota de 4 vCPU na família `standardDDSv4Family` em `eastus` (é o padrão do Free Trial).

## Passos

| # | Comando | O que faz | Custo |
|---|---|---|---|
| 1 | `py -3.10 -m cloud360.azure_real.azure_lab preflight` | Somente leitura: oferta, spending limit, quota regional, restrições da VM | 0 |
| 2 | `… provision` | Faz, em ordem: providers, RG `rg-cloud360-de-lab` (tag `expires` +72 h), budget R$ 90 com alertas 50/90/100 %, ADLS Gen2, ADF, workspace Databricks `premium`, papel Contributor da MI do ADF **só no workspace**, notebook, job e linked service MSI. O pipeline é publicado via REST do ARM. | NAT + IP ≈ US$ 0,05/h a partir daqui |
| 2a | Abrir `https://<workspace-host>` uma vez no navegador | Um workspace novo só inicializa no primeiro login de um admin. Sem isso a API responde `Did not find workspace`. | 0 |
| 3 | `… run --rows 200000` | Roda o job direto (Jobs API) e depois o pipeline ADF que dispara o mesmo job. Grava a evidência em `_private/cloud360/azure/runs/` | ≈ US$ 0,10 a 0,15 por execução de job |
| 4 | `… export` | Backup do que só existe na nuvem: definições de job e pipeline, histórico de runs, metastore, tabelas UC com propriedades e grants, inventário, papéis e custo lançado | 0 |
| 5 | `py -3.10 -m cloud360.azure_real.session_record` | Consolida tudo em evidência indexável e em `AZURE_REAL_RESULTS.json`, que o dashboard lê | 0 |
| 6 | `… destroy --yes` | Cancela runs; apaga o workspace (e com ele o grupo gerenciado com NAT, IP, VNet e storage), depois o RG e o budget; verifica | zera |
| 7 | `… verify` e `session_record --state DESTROYED_VERIFIED` | Confirma que nada sobrou e registra no dashboard | 0 |

## Armadilhas reais, já tratadas no kit

1. **SKU `trial` do Databricks:** a criação é recusada em Free Trial e Students
   (`TrialSkuNotSupportedForSubscriptionType`). O kit usa `premium`, que o Unity Catalog exige de qualquer forma.
2. **Série v5 das VMs:** aparece como `NotAvailableForSubscription` no Free Trial. O kit usa `Standard_D4ds_v4`, que
   cabe na quota inteira de 4 vCPU.
3. **Auto-compactação no DBR 18:** a `OPTIMIZE` automática disputa commits com DML sequencial
   (`DELTA_CONCURRENT_WRITE`). A configuração de sessão **não** basta em tabela gerenciada pelo UC. O notebook
   desliga a propriedade `delta.autoOptimize.autoCompact` e envolve MERGE, DELETE e RESTORE em retry idempotente
   com limite.
4. **`az datafactory pipeline create`:** a extensão descarta o tipo `DatabricksJob`. O kit publica pipeline e
   linked service com `PUT` no ARM.
5. **Custo no portal:** o Cost Management lança o consumo com 8 a 24 h de atraso. O "0 % usado" logo após rodar não
   significa custo zero.
6. **Budget:** ele **alerta, não desliga nada**. Quem impede cobrança no cartão é o spending limit da oferta.

## O que esta sessão não prova

Trigger agendado do ADF, Copy Activity com Integration Runtime, Self-hosted IR, Key Vault, Log Analytics com
diagnostic settings, rede privada, Photon, liquid clustering e UNDROP.
