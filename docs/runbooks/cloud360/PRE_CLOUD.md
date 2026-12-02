# Etapas locais antes do MCP das nuvens

O orçamento em nuvem real é R$ 0. A ordem e os critérios de aceite
ficam no [plano mestre na raiz](../../../CLOUD360_PLANO_MESTRE.md). Consulte o
[plano ampliado](../../plans/Plano_Master_Argus_AWS_Data_AI_2026.md)
e o [índice de evidências](../../evidence/cloud360/index.json).

| Frente | Prova disponível | Trabalho pendente |
| --- | --- | --- |
| Customer360 e CDC | Demo em loopback e reconciliação incremental no DuckDB | PR-14 comparou os checksums no Spark/Delta. A suíte completa do Argus e a integração com o broker ficam pendentes. |
| PostgreSQL | PR-14 provou migração SQL, rollback, benchmark e restore de 40.000 linhas | Integrar Flyway e revisar IaC PostgreSQL sem apply. |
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

## Spark e Delta no WSL

A prova usou Spark SQL 3.5.3, Delta 3.2.1 e Java 17 no Ubuntu WSL.
A compra Bronze verificada alimentou a carga inicial. O merge, replay e
tombstone produziram os mesmos hashes do Gold que a referência DuckDB.
A prova foi executada por script de laboratório e o relatório está no índice.
[Compatibilidade Delta](https://docs.delta.io/releases/)

## PostgreSQL local

Em Python 3.10 no Windows com Ubuntu no WSL, execute da raiz:

```powershell
py -3.10 -B -S -m cloud360.postgres_proof --bootstrap
```

O bootstrap baixa somente pacotes públicos Ubuntu, verifica o checksum
divulgado no índice APT e prepara o runtime temporário. Para usar binários
locais já disponíveis, passe `--bin /usr/lib/postgresql/16/bin`. O teste
cria um cluster efêmero com socket privado e sem listener TCP. A prova
executa a migração, rollback e reaplicação do índice, roda `EXPLAIN` e
confere o hash do CSV restaurado. A execução bem-sucedida remove o cluster.

A migração é SQL nesta fatia. A prova registra tempos da amostra sintética,
que variam conforme cache e carga do host. [PostgreSQL pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html)
