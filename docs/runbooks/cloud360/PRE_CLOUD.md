# Etapas locais antes do MCP das nuvens

O orçamento em nuvem real é R$ 0. Consulte o
[plano ampliado](../../plans/Plano_Master_Argus_AWS_Data_AI_2026.md)
e o [índice de evidências](../../evidence/cloud360/index.json).

| Frente | Prova disponível | Trabalho pendente |
| --- | --- | --- |
| Customer360 e CDC | Demo em loopback e reconciliação incremental no DuckDB | Executar Spark/Delta com Bronze Customer360 e comparar os checksums. |
| PostgreSQL | Insights SQL provados no SQLite | Validar PostgreSQL local com migração, benchmark e backup/restore. Revisar IaC PostgreSQL sem apply. |
| Observabilidade e stack | Formatação Terraform e configuração Compose passaram | Iniciar a stack local, conferir ingestão, painéis, alertas e rastreamento. |
| MLOps | Paridade e proveniência do manifesto RiskCredit | Validar assinatura, promoção, drift e rollback. O modelo segue em `PendingManualApproval`. |
| IA governada | Themis com consumidor sintético e MCP local de leitura | Integrar OmniMind/RAG e validar fontes, autorização, tenant e tracing. |
| Azure e GCP | Blob, GCS e Pub/Sub passaram no Floci | Validar operações adicionais quando selecionadas e conferir cobertura contra o catálogo v2. |
| Catálogo e Jarvis | Prévia v1 e registro privado de clones | Obter o catálogo v2 e integrar a instalação privada do Jarvis. |
| MCP das nuvens | MCP local PR-11 e perfis históricos | Revisar ferramentas, identidade, escopo e custo por provedor antes de pedir autorização para chamadas reais. |

## Referência incremental

Na raiz, use Python 3.10 com PyArrow, DuckDB e o Bronze privado do PR-06.

```powershell
py -3.10 -B -m cloud360.incremental_sql
```

O runner verifica o Bronze e aplica mudanças sintéticas em memória.
Os hashes do Gold são calculados após carga, atualização e exclusão.
A inicialização do Docker falhou nesta etapa. O Argus fixado define a
imagem `argus-spark-delta:3.5` e o alvo `make migration-spark-test`, que
permitem testar o engine Argus quando o runtime voltar. A comparação do
CDC Customer360 em Spark/Delta tem aceite próprio. [Compatibilidade Delta](https://docs.delta.io/releases/)
