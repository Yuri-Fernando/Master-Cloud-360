# Azure & Databricks Engineering Lab

Trilha local do adendo Azure/Databricks/Git do Master Cloud 360. Ela usa um caso fictício de transações e concessão
de crédito, com dados sintéticos e seed fixa. A prova local não usa nuvem e tem gasto R$ 0. Em separado, uma **sessão Azure real** autorizada pelo dono
(09/12/2026) provou Azure Databricks Premium com Unity Catalog e ADF disparando o job por Managed Identity, com
custo estimado de ≈ US$ 0,33 pago com crédito de Free Trial. O ambiente foi destruído e verificado (0 recursos).

## Níveis de execução

Cada etapa da prova declara o seu nível. Nenhum nível abaixo de `A_LOCAL_SPARK_DELTA` comprova o serviço gerenciado
que ele representa.

| Nível | O que significa | Exemplos |
|---|---|---|
| `A_LOCAL_SPARK_DELTA` | Spark 3.5.3 e Delta 3.2.1 reais, num contêiner local com `--network none` | filtro SQL, formatos, recuperação Delta, streaming, performance, spill |
| `A_LOCAL_PROCESS` | Código Python real no host, sem rede externa | fontes REST/CDC, reconciliação, ponte Gold→crédito, Git DR |
| `SEMANTIC_EQUIVALENT` | Executor local que interpreta um subconjunto declarado | pipeline ADF (`adf_runner.py`), Databricks Workflows (`workflow_local.py`) |
| `OFFLINE_SCHEMA_VALIDATION` | Validação de YAML/JSON contra schema, sem deploy | Databricks Asset Bundle |
| `MOCK_CLIENT` | Cliente falso com a mesma interface | Unity Catalog (grants, lineage, RBAC) |
| `OSS_EQUIVALENT` | Produto OSS no lugar do gerenciado, rotulado | PostgreSQL 16 no lugar do Cosmos DB (sem RU) |

## Como reproduzir

```powershell
py -3.10 -B -m cloud360.de_proof --quick         # ~20 min, mesmas 16 etapas em escala pequena
py -3.10 -B -m cloud360.de_proof                 # escala completa; gera DE_RESULTS/DE_DETAILS/DE_REPORT
py -3.10 -B -m cloud360.data_engineering.notebooks --execute   # 10 notebooks didáticos sobre DE_DETAILS.json
py -3.10 -B -m unittest cloud360.tests.test_de_lab cloud360.tests.test_adf_runner cloud360.tests.test_git_dr cloud360.tests.test_credit_bridge
```

Pré-requisitos: Docker com a imagem `cloud360-de-lab:3.5`, que é construída a partir de
`cloud360/data_engineering/Dockerfile`. A prova usa lock e preflight de CPU, RAM e disco, e remove os próprios
volumes ao terminar.

## Documentos

| Documento | Conteúdo |
|---|---|
| [DE_REPORT.md](DE_REPORT.md) | Resultado da prova completa por etapa |
| [DE_RESULTS.json](DE_RESULTS.json) / [DE_DETAILS.json](DE_DETAILS.json) | Números públicos, sanitizados e com varredura de privacidade |
| [ESTUDO_DE_AZURE_DATABRICKS.md](ESTUDO_DE_AZURE_DATABRICKS.md) | Fichas por pergunta, exercícios, perguntas de seguimento, roteiro de demo e glossário |
| [GABARITO_EXERCICIOS.md](GABARITO_EXERCICIOS.md) | Gabarito separado dos exercícios |
| [AZURE_REAL_PLAN.md](AZURE_REAL_PLAN.md) | Plano Azure real: custo, créditos, duração, recursos, destruição (aprovado e executado em 09/12) |
| [AZURE_REAL_SESSION.md](AZURE_REAL_SESSION.md) | Diário da sessão real: cada ação, falha, achado, custo, backup, destruição e publicação |
| [AZURE_REAL_RUNBOOK.md](AZURE_REAL_RUNBOOK.md) | Como replicar a sessão real com `cloud360/azure_real/azure_lab.py` |
| [AZURE_REAL_RESULTS.json](AZURE_REAL_RESULTS.json) | Resumo público e sanitizado da sessão real (lido pelo dashboard) |
| [ARGUS_FINDINGS.md](ARGUS_FINDINGS.md) | Contradições encontradas no Argus, documentadas sem alterar o repositório |
| [`notebooks/de_lab/`](../../../notebooks/de_lab/) | 10 notebooks executáveis |

## Limites

- O throughput local não pode ser extrapolado para um cluster. Os tempos medem uma máquina, com contenção declarada.
- O runner ADF e o executor de Workflows cobrem um subconjunto declarado: não são ADF nem Lakeflow Jobs.
- O Unity Catalog mock não comprova enforcement de grants. O PostgreSQL não reproduz RU, consistência ou
  particionamento físico do Cosmos.
- Photon, liquid clustering e UNDROP não foram exercitados, porque exigem Databricks Runtime.
