# PR-26 · FinOps: consumo medido e custo hipotético

> **Custo cobrado: R$ 0.** Tudo roda nesta máquina. Os valores em dólar são uma
> **estimativa hipotética**: o consumo medido no laboratório multiplicado pelos
> preços públicos de lista da AWS. Não vêm de fatura nem de conta, e servem só
> para comparar arquiteturas.

## O que é medido

A prova reaproveita o ambiente do [balanceamento](LOAD_BALANCER.md) e do
[multi-tenant](MULTI_TENANT.md): três réplicas do workload atrás do HAProxy,
com quotas por tenant.

| Fase | O que acontece | Medida |
| --- | --- | --- |
| Ociosa (20 s) | Réplicas no ar sem tráfego | CPU-segundos de cada réplica (psutil) |
| Carga (30 s) | `tenant-small` 30 req/s, `tenant-medium` 90 req/s e `tenant-large` 240 req/s ao mesmo tempo, abaixo das quotas, pelo k6 em modo de taxa fixa | CPU-segundos e pico de memória de cada réplica, requisições atendidas por tenant (métricas das réplicas), latência (k6) |

## Como o custo é calculado

O ratecard manual está em
[`cloud360/labs/finops/ratecard.json`](../../../cloud360/labs/finops/ratecard.json).
Ele usa preços de lista on-demand, us-east-1, Linux/x86, sem free tier, sem
Savings Plans e sem Spot. Cada item tem a página de origem e a data em que foi
consultado. Confira os valores na página antes de citá-los.

| Item | Preço de lista |
| --- | --- |
| Lambda, requisição | US$ 0,20 por milhão |
| Lambda, duração | US$ 0,0000166667 por GB-s |
| Fargate, vCPU | US$ 0,04048 por vCPU-hora |
| Fargate, memória | US$ 0,004445 por GB-hora |

`cloud360/finops.py` projeta a taxa medida para 730 horas e calcula três
arquiteturas:

| Arquitetura | Regra |
| --- | --- |
| Fargate · tamanho padrão | 3 tarefas (uma por réplica do lab) de 1 vCPU e 2 GB, um tamanho padrão comum |
| Fargate · right-sizing | A combinação de tamanho válida mais barata que mantenha a CPU medida em até 60 % do vCPU, com memória ≥ 1,25 × o pico medido e no mínimo 2 tarefas |
| Lambda | Requisições projetadas × duração cobrada (p50 medido pelo k6, arredondado para cima em ms) × memória (≥ 128 MB, 1,25 × o pico medido) |

O custo de cada arquitetura é rateado entre os tenants pela proporção de
requisições. A saída segue nomes de colunas do FOCUS (`ListCost`,
`BilledCost`, `EffectiveCost`, `ConsumedQuantity`…), com `BilledCost` e
`EffectiveCost` sempre 0.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_finops
py -3.10 -B -m cloud360.finops_proof
```

## Resultado

Commit `a921f67`, árvore limpa: `cloud360-pr26-finops-3ab1b0bb2b66`, 14/14 PASS.

Medido: 10.803 requisições em 30 s (360,1 req/s), 0,20 núcleo de CPU somando
as três réplicas, 0,004 núcleo na fase ociosa e 22,4 MB de pico de memória
por réplica. O p50 foi de 2 ms.

| Arquitetura | Dimensionamento | US$/mês (hipotético) | US$ por milhão de inferências |
| --- | --- | --- | --- |
| Fargate · tamanho padrão | 3 × 1 vCPU / 2 GB | 108,12 | 0,1143 |
| Fargate · right-sizing | 2 × 0,25 vCPU / 0,5 GB | 18,02 | 0,0190 |
| Lambda | 128 MB, 2 ms por requisição | 193,21 | 0,2042 |

| Tenant | Requisições | Fatia | Fargate right-sizing (US$/mês) |
| --- | --- | --- | --- |
| tenant-large | 7.201 | 66,7 % | 12,01 |
| tenant-medium | 2.701 | 25,0 % | 4,51 |
| tenant-small | 901 | 8,3 % | 1,50 |

- **Desperdício.** No tamanho padrão, a carga medida usa 6,7 % da CPU paga,
  o que dá US$ 100,93 por mês de capacidade paga e não usada. Sem tráfego, o
  uso cai para 0,13 %, e a conta do Fargate continua a mesma.
- **Right-sizing.** Economiza US$ 90,10 por mês em relação ao tamanho padrão.
- **Ponto de equilíbrio.** Abaixo de 33,6 req/s sustentadas, o Lambda sai mais
  barato que o Fargate com right-sizing. À taxa medida (360 req/s), o Fargate
  sai cerca de dez vezes mais barato.
- Dashboard 6/6 em desktop e celular, com a seção FinOps
  (`cloud360-pr16-ui-7e0f735504c9`).

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `fa535a5f9e5a` | FAIL 13/14 | O custo por mil inferências, arredondado a 4 casas, virou 0. Passou a ser reportado por milhão |
| `2161c7ddfee7` | PASS 14/14 | Árvore com alterações |
| `3ab1b0bb2b66` | PASS 14/14 | Árvore limpa |

## Limites

- A CPU foi medida no processador desta máquina, que não é um vCPU do
  Fargate. A conversão é aproximada.
- A duração cobrada do Lambda usa a latência de ponta a ponta medida pelo k6.
  Um Lambda real teria cold start, e o runtime Python costuma cobrar mais que
  2 ms por invocação. A comparação favorece o Lambda, e mesmo assim ele sai
  mais caro à taxa medida.
- Ficaram de fora: load balancer ou API Gateway na frente do Fargate,
  transferência de dados, logs, armazenamento e impostos. Taxa constante 24
  horas por dia é uma hipótese, não um perfil de tráfego real.
- Os preços mudam. A data da consulta está no ratecard, e nenhuma API de
  preços ou conta da AWS foi consultada.
