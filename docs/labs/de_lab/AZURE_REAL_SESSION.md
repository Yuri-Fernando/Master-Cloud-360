# Sessão Azure real · Azure & Databricks Engineering Lab

Diário cronológico da sessão real que o dono autorizou em 09/12/2026. O plano está em [AZURE_REAL_PLAN.md](AZURE_REAL_PLAN.md).
IDs de assinatura, tenant e e-mails ficam fora deste arquivo. A evidência bruta fica em
`_private/cloud360/azure/` (fora do Git).

## Autorização

- 09/12/2026, mensagens do dono: "Vamos começar a criar" e "eu te permito faça as coisas e rodar pra conferir".
  Antes disso, ele recebeu custo, créditos, duração, recursos e plano de destruição.
- Limites que continuam valendo:
  - a assinatura não é convertida;
  - o spending limit não é removido;
  - nada de Marketplace;
  - nenhum toque em AWS, GCP, Oracle ou Coolify;
  - destruição em até 72 h.

## Linha do tempo

| UTC (aprox.) | Ação | Resultado |
|---|---|---|
| 2026-12-09 | Inspeção somente leitura (`tools/azure_readonly_inspect.py`) | Oferta `FreeTrial_2014-09-01`, `spendingLimit=On`, 0 recursos, 0 budgets. Crédito informado pelo dono no portal: R$ 1.173,99, válido até 06/01/2027. |
| 2026-12-09 | Correção da ferramenta: `AzureCliCredential(process_timeout=90)` | O `az` no Windows passou do timeout padrão de 10 s para emitir o token |
| 2026-12-09 | Registro de 10 resource providers (Databricks, DataFactory, Compute, Network, KeyVault, ManagedIdentity, Insights, OperationalInsights, Consumption, CostManagement) | Todos `Registered`. Sem custo. |
| 2026-12-09 | Quota lida em `eastus` | `cores` regional = 4, família DDSv5 = 4. Cabe um nó D4ds_v5, e só um. |
| 2026-12-09 | `az group create rg-cloud360-de-lab` (eastus) | Tags `project=cloud360-de-lab`, `expires=2026-12-12T14:02Z` |
| 2026-12-09 | Budget `budget-cloud360-de-lab` filtrado no RG, com alertas em 50% e 90% (real) e 100% (previsto) para o papel Owner | Valor 90 **na moeda de cobrança**. O crédito aparece em R$, e a API de billing não devolveu a moeda, então o valor de 15 (lido como US$) foi corrigido para 90, o equivalente a R$ 90 do teto aprovado. O budget **só alerta, não desliga nada**. |
| 2026-12-09 | ADLS Gen2 `stc360delab*` (Standard_LRS, HNS, TLS 1.2, sem acesso público a blob) e Azure Data Factory `adf-c360-delab-*` | Os dois em `Succeeded`. Custo parado ≈ 0. |
| 2026-12-09 | Workspace Databricks SKU `trial` | **Recusado**: `TrialSkuNotSupportedForSubscriptionType`. O trial Premium de 14 dias não existe para Free Trial nem Students. O DBU passa a sair do crédito a preço de lista. |
| 2026-12-09 | Workspace Databricks `dbw-c360-delab`, SKU `premium` (exigido pelo Unity Catalog) | `Succeeded`. O grupo gerenciado contém NAT Gateway, IP público, VNet, NSG, storage do workspace, identidade gerenciada e `unity-catalog-access-connector` (UC automático). **Custo por hora contínuo: NAT + IP ≈ US$ 0,05/h**, pago com o crédito. Nenhum cluster ligado. |
| 2026-12-09 | Primeira chamada REST ao workspace com token AAD | `400 Did not find workspace with specified org ID` por mais de 10 min. O workspace aguarda o primeiro acesso de um administrador pelo portal. |
| 2026-12-09 | O dono fez o primeiro login no workspace | A API passou a responder. **Unity Catalog real:** metastore `metastore_azure_eastus` (eastus) e catálogos `dbw_c360_delab`, `samples` e `system`. |
| 2026-12-09 | Job efêmero 1 (`runs/submit`, nó único `Standard_D4ds_v5`, LTS mais recente) | **Falhou antes de ligar**: `CLOUD_PROVIDER_RESOURCE_STOCKOUT / SkuNotAvailable` para D4ds_v5 em eastus. O setup durou 202 s e o tempo de execução foi 0, então quase não houve custo de VM ou DBU. |
| 2026-12-09 | `az vm list-skus` em eastus | Para esta assinatura Free Trial, a série v5 e várias outras famílias (DSv2, DSv3, FSv2, ESv3) aparecem como `NotAvailableForSubscription`. **Liberadas:** D4ds_v4, D4s_v4 e D4as_v4, cada uma com quota de 4 vCPU. |
| 2026-12-09 | Job efêmero 2 com `Standard_D4ds_v4`, Databricks Runtime 18.x (Scala 2.13) | **Rodou e falhou com um achado real**. Setup de 472 s, execução de 181 s (≈ 11 min de VM, < US$ 0,10). O erro foi `DELTA_CONCURRENT_WRITE`: a **auto-compactação** do Databricks (`OPTIMIZE` com `auto=true`, que remove 3 arquivos com deletion vectors) fez commit entre a leitura e a escrita da operação seguinte na mesma tabela. Isso não ocorre no Delta OSS local da prova. Correção do lab: `spark.databricks.delta.autoCompact.enabled=false` na sessão. Em produção, o equivalente é retry idempotente com limite ou desligar a auto-compactação nas tabelas que recebem DML sequencial. |
| 2026-12-09 | Job efêmero 3 (mesma configuração, auto-compactação desligada **na sessão**) | **Mesmo conflito**, agora em `readVersion` 4. Setup de 112 s e execução de 167 s. Conclusão: no DBR 18, em tabela gerenciada pelo UC, a auto-compactação é decidida pela **propriedade da tabela**, e a configuração da sessão não basta. |
| 2026-12-09 | Job efêmero 4: `ALTER TABLE … SET TBLPROPERTIES ('delta.autoOptimize.autoCompact'='false', 'delta.autoOptimize.optimizeWrite'='false')` nas tabelas do lab, mais retry limitado (4 tentativas, backoff linear) em MERGE, DELETE e RESTORE. As três operações são idempotentes. | **PASS, 5/5 checks.** `TERMINATED SUCCESS`, setup de 112 s, execução de 247 s, Spark 4.1.0 (DBR 18). Resultados abaixo. |

### Resultado do job 4: primeira prova real em Azure Databricks + Unity Catalog

| Check | Resultado real |
|---|---|
| `cdc_deletes_applied` | 200.000 linhas, 2.000 deletes via `MERGE … WHEN MATCHED AND s.op='D' AND s.seq > t.seq` |
| `late_event_lost` | O evento atrasado (`seq=2`, valor 0) não sobrescreveu o estado mais novo (`seq=3`) |
| `dataframe_equals_sql` | Filtro `amount > 1000.00`, `APPROVED`, janela `[as_of−29, as_of]` em BRT (as_of 2025-07-30): DataFrame = SQL = **63.177** linhas. **19.106** clientes com soma > R$ 1.000. |
| `restore_equals_before` | DELETE indevido: 63.177 → 15.798. `VERSION AS OF` devolveu 63.177 e o `RESTORE TABLE … TO VERSION AS OF` também, com RTO de **135 s** (inclui 1 retry) |
| `uc_grant_visible` | `GRANT SELECT … TO \`account users\`` aparece em `SHOW GRANTS`. 4 tabelas `MANAGED` em `dbw_c360_delab.c360_{bronze,silver,gold}` |

- Tempos: bronze 20,6 s, silver MERGE 33,5 s, gold 16,3 s, todos num nó D4ds_v4.
- Histórico da tabela gold: `CREATE OR REPLACE TABLE AS SELECT`, `DELETE`, **`OPTIMIZE` (automático)**, …, `SET TBLPROPERTIES`, `DELETE`.
- Mesmo com a propriedade da tabela, o RESTORE sofreu **1 conflito** e o retry limitado resolveu na segunda tentativa.
  Lição para entrevista: no Databricks, um job de DML sequencial disputa commits com a manutenção automática.
  Por isso o retry idempotente é parte do desenho, não um remendo.
### ADF orquestrando o Databricks (P2)

| UTC (aprox.) | Ação | Resultado |
|---|---|---|
| 2026-12-09 | Role assignment: identidade gerenciada do ADF → `Contributor` **só no escopo do workspace** Databricks | Verificado com `az role assignment list` (1 atribuição, ServicePrincipal) |
| 2026-12-09 | Job Databricks `c360-de-lab-medallion` (`jobs/create`): job cluster efêmero de nó único D4ds_v4, `max_concurrent_runs=1`, timeout de 45 min, 1 retry de tarefa | `job_id` criado |
| 2026-12-09 | ADF: linked service `ls_databricks_msi` (AzureDatabricks, `authentication=MSI`, sem token) e pipeline `pl_c360_medallion`, com atividade **DatabricksJob** e atividade **Fail** em `Failed`, parâmetro `rows` | Criados. **Nenhum trigger agendado**: a execução é manual e única. |
| 2026-12-09 | Primeira tentativa de `create-run` | `BadRequest: Missing required property 'type' on activity`. A extensão `az datafactory` (SDK antigo) **descartou o tipo `DatabricksJob`** ao publicar. Republicado via REST do ARM (`2018-06-01`). As atividades conferem: `DatabricksJob` e `Fail`. |
| 2026-12-09 | `pipeline create-run` manual (`rows=200000`) | **Succeeded** em 559,7 s. `RunMedallionJob` levou 548,6 s, incluindo a subida do job cluster. O run do job Databricks disparado pelo ADF terminou em `TERMINATED SUCCESS` na tentativa 0, com **5/5 checks**, números idênticos ao job 4 (63.177 / 19.106), **0 conflitos** e RTO de 77 s. |

**O que esta seção comprova de forma real:**
- o ADF orquestra um job do Azure Databricks com **Managed Identity**, sem segredo;
- a atividade `Fail` está ligada à dependência `Failed`;
- o parâmetro do pipeline é repassado ao parâmetro do job e ao widget do notebook;
- o job usa cluster efêmero.

**O que não comprova:** trigger agendado (não foi criado, de propósito, para não gerar execuções futuras), Copy
Activity com Integration Runtime e Self-hosted IR.

### Registro, backup e replicação (antes da destruição, a pedido do dono)

- **Backup do que só existe na nuvem:** `py -3.10 -m cloud360.azure_real.azure_lab export` gerou
  `_private/cloud360/azure/exports/azure_export_20261209T152953Z.json`, com SHA-256 `8ffd5c2d…`. Conteúdo:
  - 3 recursos no RG e o inventário do grupo gerenciado;
  - pipeline e linked service do ADF, mais 2 execuções do pipeline;
  - a definição do job e 5 runs;
  - metastore e catálogos;
  - 4 tabelas UC com propriedades `delta.*` e grants;
  - role assignments;
  - custo lançado: **BRL 0,00** naquele momento, por causa do atraso de lançamento. A moeda de cobrança
    confirmada é **BRL**, então o budget de 90 equivale aos R$ 90 do teto.
- **Evidência indexada:** `azure_real_2026_12_09` em `docs/evidence/cloud360/index.json`, a partir de
  `_private/cloud360/evidence/azure_real/azure-real-2026-12-09.json`. O resumo público e sanitizado está em
  [AZURE_REAL_RESULTS.json](AZURE_REAL_RESULTS.json), sem IDs de assinatura, host do workspace ou e-mail, e passou
  na varredura de privacidade.
- **Dashboard:** seção "Azure & Databricks Engineering Lab" → bloco "Sessão Azure real". Mostra tentativas, VM,
  checks, lições, tabelas UC com grants, ADF, recursos, custo, achados, comando de replicação e estado do ambiente.
- **Replicação:** kit `cloud360/azure_real/` e [AZURE_REAL_RUNBOOK.md](AZURE_REAL_RUNBOOK.md).

### Destruição e verificação (autorizada pelo dono: "destroi pra nao haver mais nenhuma cobrança")

| UTC | Ação | Resultado |
|---|---|---|
| 2026-12-09 15:43 | Export final de backup (`azure_lab export`) | `azure_export_20261209T154330Z.json`, SHA-256 `f09279a8…`: 3 recursos, 4 tabelas UC, 2 execuções ADF, 5 runs de job. Na primeira tentativa a consulta de custo levou `429 Too Many Requests`; o export passou a tolerar o throttling com retry e registro do erro, sem perder o resto. |
| 2026-12-09 15:44–15:49 | `azure_lab destroy --yes`: cancelamento dos runs ativos → exclusão do workspace Databricks (leva o grupo gerenciado `databricks-rg-*`: NAT Gateway, IP público, VNet, NSG, storage do workspace, identidade e access connector do UC) → exclusão do RG `rg-cloud360-de-lab` (ADF, ADLS, workspace) → exclusão do budget | As 4 etapas `ok=True`. Log em `azure_destroy_20261209T154950Z.json`. |
| 2026-12-09 15:49 | Primeira verificação | RG do lab, grupo gerenciado e budget ausentes. **1 recurso restante:** `NetworkWatcher_eastus` em `NetworkWatcherRG`, criado **automaticamente pela Azure** junto com a VNet do workspace. A instância não tem custo, mas não existia na inspeção inicial. |
| 2026-12-09 15:52 | `az group delete NetworkWatcherRG` e nova verificação | **0 recursos na assinatura**, igual à inspeção inicial. Os providers continuam registrados, o que não tem custo. O kit passou a tratar o Network Watcher automático no `destroy`, apagando-o só se foi o lab que o criou. |

**Estado final: DESTROYED_VERIFIED.** Nada do lab permanece faturando. O consumo real (estimado em ≈ US$ 0,33,
≈ R$ 2, pago com o crédito do Free Trial) aparece no portal com 8 a 24 h de atraso. Quando aparecer, deve ser
registrado no índice (`azure_real_2026_12_09.real_cloud_spend_brl`), no lugar do valor estimado.

### Publicação na vitrine Oracle (autorizada pelo dono: "mostra na dash da oracle … atualiza certinho na vps")

| UTC | Ação | Resultado |
|---|---|---|
| 2026-12-09 15:55 | `py -3.10 -B -m cloud360.showcase export` | Snapshot de 25 rotas, 338.339 bytes, SHA-256 `e99259cb…`, commit `bc17911`. A varredura de vazamento (segredos, e-mails, IDs de conta, GUIDs, caminhos locais) passou. Contém `/api/v1/de-lab` com 16 etapas e o bloco Azure real em `DESTROYED_VERIFIED`. |
| 2026-12-09 15:56 | `py -3.10 -B -m tools.oracle_showcase deploy` | Mexe só no contêiner `cloud360-showcase` e faz backup antes. **Verificação pública: 26/26 PASS** (`cloud360-oracle-verify-d1afe59b1f8c`). Resultados: contêiner saudável e endurecido (UID 65534, FS somente leitura, 256 MB); portas de administração fechadas no IP público; POST/DELETE de visitante recusados; Prometheus `up`; Grafana provisionado; os **16 contêineres preexistentes continuam rodando**. |
| 2026-12-09 15:57 | Checagem na URL pública da vitrine | `/api/v1/de-lab` → PASS, 16 etapas, Azure real PASS, `DESTROYED_VERIFIED`, `clean=true`. A página contém as seções `delab` e "Sessão Azure real". |

- Evidência bruta: `_private/cloud360/azure/runs/pilot_run{1..4}.json` e o notebook `c360_pilot.py` (SHA-256 `45525692…`).

## Garantias de custo (pedido do dono: "nenhum custo ou surpresa")

- A assinatura é Free Trial com spending limit ligado. Quando o crédito acaba, a Azure **desativa** os recursos e não
  cobra o cartão. A conversão para Pay-As-You-Go exige ação manual do dono e **não será feita**.
- O que custa enquanto existe:
  - **NAT Gateway + IP** do workspace (≈ US$ 0,05/h);
  - **clusters** (VM ≈ US$ 0,226/h + DBU de US$ 0,30 a 0,55/h), só enquanto ligados, com auto-terminação;
  - ADF, por execução de atividade.
  O ADLS custa centavos por GB-mês.
- Regra operacional: os clusters sempre são criados com `autotermination_minutes` ≤ 15 ou como job cluster efêmero.
  O workspace é apagado assim que as provas terminarem, para zerar NAT e IP.
