# PR-27 · BI sobre o Gold e as provas

Um dashboard de BI no Grafana, alimentado por um schema `bi` no PostgreSQL
descartável (`pg-dbre`, tmpfs). Ele segue o Lab G do plano: dados
operacionais → SQL → KPIs → dashboard → análise de custo → recomendações.
Custo em nuvem real: R$ 0. Nenhuma imagem nova: usa o PostgreSQL 16 e o
Grafana 11.3.1 que o lab já fixa.

## De onde vêm os dados

`cloud360/bi.py` lê apenas evidência indexada e verificada por SHA-256, pelas
mesmas funções que servem o dashboard da plataforma.

| Tabela | Fonte | Linhas na rodada limpa |
| --- | --- | --- |
| `bi.activity_gold` | Gold Parquet do PR-07, conferido pelo SHA-256 e pelos totais reconciliados | 1 |
| `bi.proof_runs` | Rodadas de todas as etapas no índice, incluindo as rodadas do dashboard e do stream | 44 |
| `bi.finops_architecture`, `bi.finops_tenant`, `bi.finops_facts` | Relatório do PR-26 (custo hipotético; a coluna de custo cobrado só aceita 0) | 3, 9, 1 |
| `bi.tenant_quota` | Quotas do PR-23 | 3 |
| `bi.chaos_experiment` | Experimentos do PR-25 | 4 |
| `bi.recommendations` | View com regras em SQL sobre as tabelas acima | 4 |

O Gold indexado tem um único grupo (um tenant, um dia, uma compra), porque o
PR-07 provou o pipeline com um evento. O Gold do stream do PR-18 não foi
persistido. Os painéis de receita funcionam, mas só ficam interessantes com um
Gold maior.

## Segurança

- O Grafana se conecta como `bi_reader`, que tem `CONNECT` no banco, `USAGE`
  no schema `bi` e `SELECT` nas tabelas dele, e nada mais. A sessão do papel é
  somente leitura (`default_transaction_read_only`).
- A senha do `bi_reader` é gerada por instalação e fica em
  `_private/cloud360/lab-state/secrets.json` (ignorado pelo Git), como as
  outras senhas do lab. Ela chega ao Grafana por variável de ambiente e ao
  PostgreSQL pelo stdin do `psql`. Nunca aparece em argumento de processo nem
  em arquivo do repositório.
- A carga reconstrói o schema dentro de uma transação, e cada valor passa por
  escape de literal SQL.

## Painéis do dashboard `cloud360-bi`

1. Receita, compras, clientes e ticket médio por tenant (Gold)
2. Receita diária por tenant (Gold)
3. Percentual de rodadas das provas com PASS
4. Rodadas por etapa, com quantas rodaram em árvore limpa
5. Custo mensal hipotético por arquitetura, com a coluna de custo cobrado em R$ 0
6. Rateio do custo por tenant (Fargate com right-sizing), ao lado da quota
7. Chaos e recuperação (rollback, RTO, RPO, linhas perdidas)
8. Recomendações calculadas em SQL: right-sizing, arquitetura mais barata à
   taxa medida, política de backup e concentração de receita

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_bi
py -3.10 -B -m cloud360.bi_proof      # cerca de 4 minutos; o Grafana migra o próprio banco na primeira subida
```

Para abrir o dashboard, suba os perfis `dbre` e `observability`, rode a carga
e acesse `http://127.0.0.1:13000/d/cloud360-bi`. A prova faz tudo isso e
derruba os contêineres no fim.

## Resultado

Commit `1d70801`, árvore limpa: `cloud360-pr27-bi-eeac98499fa0`, 12/12 PASS.

- Os 8 painéis devolveram linhas pela API do Grafana (`/api/ds/query`).
- A soma de compras e de valores e o número de grupos lidos pelo Grafana batem
  com o Parquet do Gold.
- O `bi_reader` não conseguiu inserir em `bi`, criar tabela em `bi` ou em
  `public`, ler uma tabela de `public` nem desligar o modo somente leitura.
- A API de datasources não devolve a senha, só o indicador de que ela existe.
- As recomendações geradas foram:
  - right-sizing de US$ 108,12 para US$ 18,02 por mês (hipotético);
  - Fargate com right-sizing é o mais barato a 360,1 req/s, e o Lambda só
    compensa abaixo de 33,59 req/s;
  - o backup a cada 2 s reduziu o RPO de 12,3 s para 2,2 s;
  - um tenant concentra 100 % da receita sintética, porque o Gold tem um grupo.

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `610a43b78da3` | FAIL 6/8 | A espera de 90 s pelo Grafana não bastou: na primeira subida ele roda as próprias migrações (cerca de 2 min nesta máquina). A espera passou a 300 s, e a verificação do datasource passou a conferir que o valor da senha não aparece na resposta |
| `e932cb36700a` | PASS 12/12 | Árvore com alterações |
| `eeac98499fa0` | PASS 12/12 | Árvore limpa |

## Limites

- Gold com um grupo (ver acima). Persistir o Gold do stream (PR-18) é o
  próximo passo natural.
- Grafana, não Superset nem Metabase: evita baixar uma imagem nova e cobre
  SQL, painéis e permissões. Camada semântica (dbt, CLOUD-059) e analytics
  embarcado com RBAC (CLOUD-046) ficam pendentes.
- O módulo não expõe métricas próprias. A auditoria de integração registra
  isso como lacuna.
