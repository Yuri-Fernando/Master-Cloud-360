# Plano Azure real · Azure & Databricks Engineering Lab — **APROVADO E EXECUTADO (09/12/2026)**

Status: **aprovado pelo dono, executado e destruído em 09/12/2026**. A execução, os desvios do plano (trial recusado, VM v4 no lugar da v5) e o custo estão em [AZURE_REAL_SESSION.md](AZURE_REAL_SESSION.md). Texto original do plano abaixo; na época, nada tinha sido provisionado. Este plano é a etapa que vem antes da aprovação expressa do dono, para orçamento
e provisionamento. Tudo que podia rodar localmente já rodou (ver [DE_REPORT.md](DE_REPORT.md)). Aqui fica só o que
**exige** Azure real para ser comprovado.

## 0. Pré-condição: inspeção somente leitura (ainda não feita)

A inspeção depende do seu login. A Azure CLI não está instalada nesta máquina, então use uma das opções:

```powershell
# opção A: login pelo navegador, só leitura
py -3.10 tools/azure_readonly_inspect.py --interactive --out _private/cloud360/azure/inspection.json
# opção B: instale a Azure CLI, rode `az login` e depois o mesmo comando sem --interactive
```

O script só envia `GET` para o Azure Resource Manager e grava em `_private/`. Ele levanta:

- a oferta da assinatura (`quotaId`, que distingue Free Trial, Students e Pay-As-You-Go);
- o `spendingLimit`;
- os recursos e resource groups que já existem;
- o registro dos providers: Databricks, Data Factory, Storage, Key Vault, Insights e ManagedIdentity;
- a quota de vCPU em `eastus` e `brazilsouth`;
- os budgets.

Saldo e validade do crédito de Free Trial e Students aparecem no portal, em Cost Management + Billing > Credits.
O ARM não expõe esses dados de forma confiável para essas ofertas.
**O plano abaixo só vale depois de a inspeção confirmar oferta, crédito, validade e quota.**

## 1. Preços usados (oficiais, sem desconto nem imposto)

Fonte: Azure Retail Prices API, snapshot de 2026-12-09 em [`azure_price_snapshot.json`](azure_price_snapshot.json),
gerado por `tools/azure_price_snapshot.py`.

| Item | eastus | brazilsouth |
|---|---|---|
| DBU Premium Jobs Compute | US$ 0,30/h | US$ 0,30/h |
| DBU Premium All-purpose Compute | US$ 0,55/h | US$ 0,55/h |
| DBU Premium **Free Trial** (Jobs e All-purpose) | **US$ 0,00/h** | US$ 0,00/h |
| VM Standard_D4ds_v5 (4 vCPU, 16 GB), Linux | US$ 0,226/h | US$ 0,36/h |
| ADF orquestração (Azure IR) | US$ 1,00 por 1.000 execuções de atividade | igual |
| ADF movimentação (Copy, Azure IR) | US$ 0,25 por DIU-hora | igual |
| ADLS Gen2 Hot LRS | US$ 0,021/GB-mês | US$ 0,033/GB-mês |
| Key Vault Standard, operações | US$ 0,03 por 10 mil | igual |
| Log Analytics, ingestão | 5 GB grátis, depois US$ 2,30/GB | 5 GB grátis, depois US$ 4,60/GB |
| IP público Standard | US$ 0,005/h | US$ 0,005/h |
| NAT Gateway (grupo gerenciado do workspace sem IP público) | **não obtido pela API; confirmar** | **não obtido** |

Premissas declaradas:

- O consumo de DBU por nó D4ds_v5 foi **assumido em 1,0 DBU/h**. Confirme na página de tipos de instância do Azure
  Databricks. A sensibilidade a 1,5 DBU/h está na tabela da seção 3.
- O câmbio foi **assumido em R$ 6,00/US$**, só para ordem de grandeza.

## 2. Arquitetura mínima (região `eastus`, a mais barata; `brazilsouth` aumenta a VM em cerca de 59%)

| Recurso | Configuração | Papel no laboratório |
|---|---|---|
| Resource group `rg-cloud360-de-lab` | tags `project=cloud360-de-lab`, `expires=<data+72h>` | contêiner único, destruído no fim |
| ADLS Gen2 | HNS, Hot LRS, contêineres `bronze/silver/gold/landing` | lake real no lugar do volume Docker |
| Azure Data Factory | o mesmo [`pl_credit_lakehouse.json`](../../../cloud360/data_engineering/adf/pl_credit_lakehouse.json) e o trigger em `Stopped` | orquestração real (hoje é o runner local) |
| Azure Databricks Premium | **trial de 14 dias, se elegível**. Job cluster de nó único D4ds_v5 com auto-terminação em 15 min | medallion, MERGE, Time Travel, RESTORE e streaming com Spark gerenciado |
| Unity Catalog | metastore da conta, com catálogo `cloud360_lab` | grants, tags e mascaramento reais (hoje mock) |
| Databricks Workflows | o [bundle](../../../cloud360/data_engineering/bundle/databricks.yml) com `bundle validate` e `deploy` no alvo `dev` | prova do bundle (hoje só validação offline) |
| MLflow | o do workspace | runs do challenger da ponte de crédito |
| Managed Identity + Key Vault | access connector com identidade gerenciada para o ADLS. O segredo da fonte REST mock vai para o Key Vault | sem chave em código |
| Azure Monitor / Log Analytics | diagnostic settings de ADF e Databricks, mais 1 alerta de falha de pipeline | observabilidade real |

Fora do escopo: rede privada (private endpoints), SQL Warehouse serverless, Photon e qualquer item de Marketplace.

## 3. Custo estimado (preço de lista, sem crédito)

| Fase | Uso | 1,0 DBU/h | 1,5 DBU/h |
|---|---|---|---|
| P1 piloto | 0,5 h de job | US$ 0,26 | US$ 0,34 |
| P2 lake e jobs | 4 h de job (medallion, recuperação Delta, streaming, ponte de crédito) | US$ 2,10 | US$ 2,70 |
| P3 notebooks | 2 h de all-purpose (exploração e demonstração) | US$ 1,55 | US$ 2,10 |
| ADF | cerca de 120 execuções de atividade e cerca de 0,7 DIU-h | US$ 0,29 | US$ 0,29 |
| ADLS, Key Vault, Log Analytics | menos de 5 GB, menos de 10 mil operações, menos de 5 GB de logs | < US$ 0,15 | < US$ 0,15 |
| IPs públicos (gerenciados) | até 72 h | US$ 0,36 por IP | igual |
| NAT Gateway | até 72 h | **desconhecido**; reduzir apagando o workspace entre fases | — |
| **Total sem NAT** | | **≈ US$ 4,7 (≈ R$ 28)** | **≈ US$ 5,9 (≈ R$ 36)** |

Com o **trial Premium do Databricks**, o DBU é US$ 0 e o compute cai para cerca de US$ 1,5, só de VM.
**Teto proposto: US$ 15 (≈ R$ 90)**, controlado por:

- budget de US$ 15 com alertas em 50% e 90%;
- limite de 12 h de compute;
- auto-terminação dos clusters;
- o próprio spending limit da assinatura, que **não** será removido.

## 4. Créditos elegíveis (a confirmar na inspeção)

- **Azure Free Trial (US$ 200 por 30 dias):** os termos da oferta excluem Marketplace, planos de suporte e itens de
  terceiros. O Azure Databricks é cobrado como serviço da própria Azure, e não pelo Marketplace, mas **não há
  declaração explícita de elegibilidade**. A confirmação vem do piloto P1: rodar 30 min e conferir em Cost
  Management, com 8 a 24 h de atraso, se o débito saiu do crédito. Se não saiu, parar.
- **Quota:** o Free Trial costuma limitar a 4 vCPU por região. Um nó D4ds_v5 usa as 4, o que basta para nó único,
  mas não para cluster multinó. A inspeção confirma o limite.
- Se a oferta for Pay-As-You-Go sem crédito, o custo acima sai do cartão. Isso exige aprovação explícita do valor.

## 5. Duração máxima e regras de parada

- No máximo **72 h** entre a criação do resource group e a destruição, com no máximo 12 h de compute somado.
- O processo para ao primeiro destes sinais:
  - alerta de 90% do budget;
  - débito fora do crédito no piloto;
  - recurso não previsto aparecendo no inventário;
  - qualquer pedido de upgrade para Pay-As-You-Go.
- Nunca: converter a assinatura, remover o spending limit, habilitar serviço não coberto ou usar Marketplace.

## 6. Plano de destruição (ordem obrigatória e verificação)

1. Cancelar runs ativos e encerrar clusters. Pausar e desligar o trigger do ADF.
2. Exportar a evidência: run ids, histórico Delta, lineage do UC e custos por recurso.
3. Excluir o **workspace Databricks**. Isso apaga o grupo gerenciado `databricks-rg-*`: VNet, NAT, IPs e storage do DBFS.
4. Excluir o **ADF**, o **ADLS** e o access connector.
5. Excluir o **Key Vault** e fazer o **purge** (criado sem purge protection, justamente para isso).
6. Excluir o **Log Analytics workspace** com `force`, sem esperar a recuperação de 14 dias.
7. Excluir o resource group `rg-cloud360-de-lab`.
8. Verificar:
   - a lista de recursos da assinatura igual à da inspeção inicial;
   - nenhum `databricks-rg-*` restante;
   - nenhuma role assignment órfã;
   - o budget removido;
   - no dia seguinte, o custo do período conferido em Cost Management.
9. Registrar tudo no índice de evidências com o status real. O catálogo do metastore UC da conta não tem custo e
   fica documentado.

## 7. O que precisa da sua aprovação expressa

1. Rodar a inspeção somente leitura (seção 0). Depende do seu login.
2. Depois do resultado da inspeção, aprovar o **orçamento (teto de US$ 15)** e o **provisionamento** das seções 2 a 6,
   na região escolhida (`eastus` recomendada).
3. Alternativa de custo zero: a **Databricks Free Edition** (nível C). Ela prova Databricks, mas **não** prova Azure
   Databricks, ADF, ADLS nem Managed Identity. Também precisa de autorização para o login.
