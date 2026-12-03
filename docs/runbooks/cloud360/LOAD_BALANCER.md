# PR-22 · Balanceamento com HAProxy

Três réplicas do workload de crédito atrás de um HAProxy, todas nesta máquina e
no loopback. Este lab é a versão local do que um ALB, um Azure Load Balancer,
um Cloud Load Balancing ou um OCI Load Balancer fazem na nuvem. Custo em nuvem
real: R$ 0.

## Peças

| Peça | Arquivo | Papel |
| --- | --- | --- |
| Balanceador | `cloud360/labs/loadbalancer/haproxy.cfg` | `roundrobin`, health check HTTP a cada 1 s (2 falhas tiram a réplica e 2 sucessos a devolvem), `maxconn 16` por réplica igual ao bulkhead, fila de 3 s, retry só em falha de conexão ou resposta vazia, `redispatch` |
| Serviço | `cloud360/labs/compose.yml`, perfil `loadbalancer` | `haproxy:3.0.32-alpine` (digest `457d1c0d…`), rootfs somente leitura, sem capacidades, `no-new-privileges`, 128 MiB, portas só em `127.0.0.1` |
| Carga | `cloud360/labs/loadtest/lb.js` | k6 com VUs constantes. Imprime um resumo JSON numa linha |
| Prova | `cloud360/lb_proof.py` | 15 verificações, com teardown |
| Testes | `cloud360/tests/test_loadbalancer.py` | Endurecimento do serviço, backends e bulkhead, Host permitido, retry seguro, parser de métricas |
| Interface | `/api/v1/loadbalancer`, `cloud360_platform` com `section=loadbalancer` e a seção **Balanceamento** do dashboard | Leitura da última prova indexada |
| Métricas | job `loadbalancer` no Prometheus (`host.docker.internal:18404/metrics`) | Exportador nativo do HAProxy: `haproxy_backend_*` e `haproxy_server_status` |

Portas: front end `18090`, estatísticas e métricas `18404` e runtime API
`19999` (nível admin). Todas ficam só no loopback.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_loadbalancer
py -3.10 -B -m cloud360.lb_proof              # 30 VUs por 20 s
py -3.10 -B -m cloud360.lb_proof --vus 60 --duration 30
```

## O que a prova cobre

1. **Saúde.** As três réplicas aparecem `UP` no runtime API, e o front end recusa um Host estranho com 403.
2. **Distribuição.** 600 requisições pelo balanceador dão 200 para cada réplica,
   contadas nas métricas de cada uma.
3. **Uma réplica contra três.** A mesma carga do k6 vai direto para uma réplica
   e depois para o HAProxy.
4. **Queda.** Com o k6 rodando, a réplica r2 é morta. O HAProxy a marca `DOWN`,
   e o retry com `redispatch` manda as requisições para as outras. Depois a r2
   sobe de novo, volta a `UP` e recebe a sua parte numa rajada nova.
5. **Drenagem.** `set server workload/r3 state drain` faz a r3 parar de receber
   requisições novas. `state ready` a devolve ao rodízio.
6. **Métricas.** O exportador Prometheus publica as séries do backend e dos servidores.

## Resultado

Commit `0692644`, árvore limpa: `cloud360-pr22-lb-182043bb12cf`, 15/15 PASS.

| Alvo (30 VUs, 20 s) | Requisições | Req/s | Atendidas | Recusadas (503) | p95 |
| --- | --- | --- | --- | --- | --- |
| Uma réplica | 42.559 | 2.127 | 29.482 | 13.077 (30,7 %) | 26,2 ms |
| HAProxy + 3 réplicas | 37.866 | 1.892 | 37.866 | 0 | 30,4 ms |

- Atendidas: 1,28 vez o total da réplica sozinha, com o mesmo número de VUs.
- A réplica caída foi detectada em 1,98 s e voltou ao rodízio em 0,88 s. Das
  85.459 requisições feitas durante a queda, nenhuma falhou.
- Na drenagem, a r3 recebeu 0 de 300 requisições. Depois do `ready`, voltou a
  receber 100 de cada 300.

**Como ler o req/s.** O total de req/s ficou parecido nos dois cenários e varia
entre rodadas (1.900 a 2.400). Quem limita é a CPU desta máquina, que divide o
cliente k6 e as três réplicas. O ganho medido é de **goodput**: com o
balanceador, todas as requisições foram atendidas. Sozinha, a réplica recusa
cerca de 30 % pelo bulkhead. O excesso espera na fila do HAProxy (`maxconn 16`
por réplica) em vez de virar 503. Os tempos valem para esta máquina e não
representam um balanceador gerenciado na nuvem.

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `ed38b6c8bdbb` | FAIL 11/15 | O parser esperava `code="2xx"`, mas o workload usa `code="200"` |
| (sem evidência) | Interrompida | Um erro transitório do Docker Desktop no teardown escapou do `finally`, e a r2 não subiu em 20 s. O teardown passou a tentar 3 vezes e o reinício da réplica, 3 vezes com 30 s cada (`c3d716f`) |
| `240df7ad1d4e` | FAIL 14/15 | O k6 já tinha terminado quando a r2 voltou. O retorno passou a ser verificado com uma rajada própria (`0692644`) |
| `182043bb12cf` | PASS 15/15 | Árvore limpa |

## Limites

- Réplicas, balanceador e cliente dividem a mesma CPU. Um teste de escala real
  precisa de máquinas separadas.
- Sem TLS e sem sticky sessions, porque o workload não guarda estado.
- A runtime API em nível admin fica exposta só no loopback, para o lab. Em
  produção ela ficaria num socket local ou restrita por ACL.
- Uma VPS Oracle Always Free pode servir para repetir o lab numa máquina
  separada, sem custo. Usar a VPS é decisão da sessão conjunta e não foi feito
  aqui.
