# PR-28 · Matriz de mercado e vagas

A F3 do plano pede a matriz SERVIÇO → DEMANDA → PROVEDOR → SUPORTE FLOCI →
ALTERNATIVA OPEN SOURCE → REPOSITÓRIO → TESTE → EVIDÊNCIA → PRIORIDADE. Ela
fica em [CLOUD360_MARKET_MATRIX.md](../../market/CLOUD360_MARKET_MATRIX.md),
com a versão em JSON ao lado. As duas são geradas por `tools/market_matrix.py`.
Não há rede nem conta de nuvem envolvidas: custo R$ 0.

## Fontes

| Fonte | Onde | Controle |
| --- | --- | --- |
| Matriz semente de 62 capacidades | inbox privado (`handoff/inbox/`, fora do Git) | SHA-256 fixado em `cloud360/catalog.py` |
| Amostra de 10 vagas | `cloud360/labs/market/job_sample_2026-11-23.json` | O texto de cada vaga, a URL e a empresa precisam aparecer no adendo de SHA-256 fixado |
| Dicionário de termos por capacidade | `cloud360/labs/market/terms.json` | Revisado à mão; palavras genéricas (segurança, Python, SQL, cloud) ficam de fora |
| Módulos com prova | `cloud360/platform_modules.json` | A mesma fonte da auditoria de integração |

## Regras

- **Demanda** é quantos dos 10 anúncios citam um termo da capacidade. Cada
  anúncio conta uma vez por capacidade. A amostra é uma seleção, não um censo,
  e o número não estima frequência de mercado.
- **Nível**, pela escala do adendo:
  - D0: catalogado;
  - D1: o Floci declara suporte, sem teste nosso;
  - D3: um módulo tem status de prova, evidência indexada e teste.
  A documentação nunca promove uma capacidade a D3.
- **Pontuação** de 0 a 100, pela fórmula interna do adendo:
  - 0,35 de demanda;
  - 0,25 de reúso nos repositórios citados pela semente;
  - 0,20 de viabilidade no Floci;
  - 0,10 de prova;
  - 0,10 de baixo risco de custo.
  Não é estatística.
- **Repositório planejado** vem da semente e não foi verificado. Os níveis D3
  estão implementados neste repositório, nos módulos listados.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_market_matrix
py -3.10 -B -m tools.market_matrix build   # regenera docs/market/
py -3.10 -B -m tools.market_matrix check   # falha se o que está commitado não bate
py -3.10 -B -m tools.market_matrix proof   # grava a rodada em _private/cloud360/evidence/pr28
```

Sem a semente no inbox, `build` e `proof` param com erro. O teste que compara
os arquivos é pulado, e os demais testes conferem demanda e níveis a partir da
amostra, do dicionário e dos módulos.

## Resultado

O código entrou no commit `339e92a`, e a rodada
`cloud360-pr28-market-c89f8e91a648` rodou em árvore limpa: 6/6 PASS.

- Capacidades da semente por nível: 24 em D3, 25 em D1 e 13 em D0.
  - Cobertura documental: 49/62.
  - Funcionalidade comprovada: 24/62.
- 27 capacidades da semente aparecem em pelo menos um anúncio. Delas, 14 têm
  prova local.
- Próximas pela pontuação, entre as que têm demanda e ainda não têm prova:
  1. SQL analytics serverless (CLOUD-017, 6/10). Já tem o CDC em DuckDB, mas
     falta a prova Athena/BigQuery.
  2. CI/CD (CLOUD-035).
  3. Warehouse analítico (CLOUD-026).
  4. Containers e imagens (CLOUD-012).
  5. Streaming analytics (CLOUD-049).
  6. Workflows (CLOUD-021).
  7. Data Catalog (CLOUD-024).
  8. Airflow (CLOUD-047).
  9. Governança de dados (CLOUD-050).
  10. Kubernetes (CLOUD-032).
- A amostra cobre 7 das 18 famílias de cargo do plano. SRE, FinOps, DBRE,
  Cloud Security, LLMOps, AIOps, Backend, Software Engineer, Cloud Engineer,
  Data Scientist e ML Engineer não aparecem nela.

Depois do PR-29 (k3s), a rodada `cloud360-pr28-market-03e94a9199f5`, em
`d7c11bf`, mostra 27/62 capacidades em D3 e 51/62 documentadas, com 16 das 27
citadas na amostra provadas. Kubernetes (CLOUD-032), autoscaling (CLOUD-058) e
containers e imagens (CLOUD-012) passaram a D3, e CI/CD (CLOUD-035) assumiu o
topo da lista de próximas.

## O que a matriz corrigiu

- O `incremental_sql` (CDC em DuckDB, PR-13) não tinha teste unitário.
  Ganhou `cloud360/tests/test_incremental_sql.py`, com 5 testes:
  - a reconciliação com o Gold de referência;
  - o replay idempotente;
  - a tombstone, que uma mudança antiga não ressuscita;
  - o rollback do lote em conflito;
  - a recusa de operação inválida.
  Com isso, CLOUD-017 e CLOUD-025 passaram a contar como D3 pelo módulo.
- O laboratório de balanceamento com HAProxy (PR-22) não apontava para
  CLOUD-034 e passou a apontar.

## Limites

- A amostra tem 10 anúncios coletados em 23/11/2026, e só um deles traz data
  de publicação. As URLs não foram revisitadas.
- A pesquisa ampla de vagas pedida no plano ainda não foi feita (as 18
  famílias, com requisitos obrigatórios e desejáveis, certificações e
  tendências). A coleta e a deduplicação ficam abertas para uma próxima
  amostra, que entra como um novo arquivo `job_sample_<data>.json`.
- O casamento por termos não separa requisito obrigatório de desejável. Um
  termo ausente do resumo do adendo não conta como demanda.
