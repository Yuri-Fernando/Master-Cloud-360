# PR-23 · Multi-tenant com quotas por plano

Cada tenant tem um plano, e o balanceador aplica a quota do plano antes de a
requisição chegar às réplicas. Este lab usa a mesma estrutura do
[balanceamento](LOAD_BALANCER.md): três réplicas, HAProxy e k6, tudo no
loopback. Custo em nuvem real: R$ 0.

## Como funciona

O front end `tenants` (`127.0.0.1:18091`) faz quatro coisas:

1. Recusa com **400** qualquer `X-Tenant-Id` fora de `tenant-small`,
   `tenant-medium` e `tenant-large`, e também a requisição sem esse header.
2. Rastreia o tenant numa stick-table (`tenant_rates`).
3. Aplica a quota do plano: 50 req/s para small, 150 para medium e 400 para large.
4. Responde **429** quando a taxa de requisições **admitidas** no último segundo
   chega à quota.

O contador é um `gpc_rate` que só sobe depois que a requisição passa pela
quota. Contar todas as requisições (`http_req_rate`) bloquearia por completo o
tenant que inunda o sistema, porque as próprias recusas manteriam a taxa acima
do limite.

O front end `web` (`18090`) continua sem quota e serve de comparação no teste do
vizinho barulhento.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_loadbalancer
py -3.10 -B -m cloud360.tenant_proof
```

## O que a prova cobre

| Etapa | Verificação |
| --- | --- |
| Admissão | Tenant desconhecido e header ausente recebem 400; tenant conhecido recebe 200 |
| Quotas | Cada plano é inundado sozinho (20 VUs por 10 s). A vazão admitida fica entre 80 % e 120 % da quota, e as recusas são todas 429, nunca 503 |
| Vizinho barulhento | `tenant-medium` mantém 100 req/s fixas (modelo aberto do k6) enquanto `tenant-small` inunda com 40 VUs: primeiro sem quota, depois com quota |
| Medição | Contagem por tenant na stick-table do balanceador e nas métricas `cloud360_http_requests_total{tenant=…}` das réplicas |

## Resultado

Commit `fdcc498`, árvore limpa: `cloud360-pr23-tenants-4c0eba19c309`, 13/13 PASS.

| Tenant | Quota | Admitidas | Atendidas | Recusadas (429) |
| --- | --- | --- | --- | --- |
| tenant-small | 50 req/s | 50,1 req/s | 501 | 88.033 |
| tenant-medium | 150 req/s | 150,0 req/s | 1.500 | 82.400 |
| tenant-large | 400 req/s | 400,0 req/s | 4.000 | 72.458 |

| Vítima (`tenant-medium`, 100 req/s) | p95 | Falhas |
| --- | --- | --- |
| Sozinha | 2,5 ms | 0 % |
| Com `tenant-small` inundando sem quota (2.478 req/s) | 22,7 ms | 0 % |
| Com `tenant-small` inundando com quota (admitido a 50 req/s) | 4,6 ms | 0 % |

Sem quota, a inundação ocupa as réplicas e a fila do HAProxy, e o p95 da
vítima fica 9 vezes maior. Com a quota, o tenant que inunda é contido na borda
e a vítima volta a perto do tempo que tinha sozinha.

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `f369f415d52b` | FAIL 12/13 | A entrada do `tenant-large` na stick-table expirou (30 s) antes da leitura final |
| `fc33661a9f44` | FAIL 12/13 | A tabela passou a ser lida logo após as quotas, mas a entrada do `tenant-small`, que roda primeiro, já tinha expirado. A expiração subiu para 2 min (a janela da quota continua de 1 s) |
| `40b06396398a` | PASS 13/13 | Árvore com alterações |
| `4c0eba19c309` | PASS 13/13 | Árvore limpa |

## Limites

- O isolamento aqui é de **capacidade**, na borda. O isolamento de **dados**
  por tenant é o da Customer360 (PR-12: endpoint por tenant e cliente, escopo
  testado).
- O tenant vem de um header que o cliente envia. Em produção ele viria de uma
  identidade autenticada (token assinado), nunca de um header livre.
- As quotas são por instância do HAProxy. Com várias instâncias seria preciso
  sincronizar as tabelas (peers) ou usar um limitador central.
- Os tempos valem para esta máquina, com cliente e servidores na mesma CPU.
