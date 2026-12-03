# PR-25 · Chaos controlado e drill de backup/restore

Falhas injetadas de propósito, com prazo, escopo e recuperação verificada. Os
alvos são contêineres descartáveis do projeto Compose `cloud360-lab`: um
PostgreSQL em tmpfs (perfil `dbre`) e dois contêineres do perfil `chaos`.
Nenhum deles publica porta no host. Custo em nuvem real: R$ 0.

## Como um experimento roda

`cloud360/chaos.py` executa cada experimento nesta ordem:

1. **Raio de impacto.** Todo alvo precisa ser um contêiner do projeto
   `cloud360-lab`, ter o rótulo `cloud360.lab=true` e estar declarado no
   experimento. Se não estiver, nada é injetado (falha fechada).
2. **Estado estável.** A hipótese precisa valer antes da falha; senão o
   experimento é abortado (`ABORTED`).
3. **Injeção**, com prazo máximo.
4. **Rollback**, executado sempre, mesmo quando a injeção falha.
5. **Recuperação**, verificada dentro de um orçamento de tempo.

O experimento só passa se o rollback terminar dentro do prazo e a recuperação
for confirmada.

## Alvos do perfil `chaos`

| Contêiner | Papel | Limites |
| --- | --- | --- |
| `chaos-probe` | Grava uma linha por ciclo no `pg-dbre` e imprime `OK` ou `FAIL` com o número da linha. Os horários vêm do `docker logs -t` | Para sozinho após `PROBE_SECONDS`; cada tentativa tem `connect_timeout` de 1 s e `timeout 3`; 64 MiB, `read_only`, sem capabilities |
| `chaos-memory` | Aloca `ALLOC_MB` de memória e termina | 48 MiB sem swap, sem rede, 0,5 CPU, 16 processos, `restart: on-failure:2` |

## Experimentos

| Experimento | Falha | Hipótese |
| --- | --- | --- |
| Perda de dependência | `docker compose pause pg-dbre` por 6 s | O cliente falha rápido, volta em até 3 s depois do unpause e nenhuma escrita confirmada se perde |
| Pressão de memória | `chaos-memory` tenta alocar 256 MiB | O kernel mata só esse contêiner, que é reiniciado duas vezes e fica parado; o banco ao lado continua saudável. Uma rodada de controle com 8 MiB termina sem erro |
| Drill de restore, um backup | Um `pg_dump` aos 3 s; aos 15 s o contêiner do banco é removido (tmpfs: todas as linhas somem) | O banco volta do backup, verificado por SHA-256, e aceita escritas em até 30 s, sem buraco antes do ponto do backup |
| Drill de restore, backup a cada 2 s | O mesmo, com `pg_dump` a cada 2 s | O mesmo, e o RPO fica dentro do intervalo de backup |
| Backup truncado | Metade do último backup | O checksum não confere e o `pg_restore` recusa o arquivo |

O RTO vai do evento `kill` do contêiner (relógio do Docker) até a primeira
escrita confirmada depois dele. O RPO vai da última escrita confirmada que
voltou no restore até o mesmo evento. Os dois usam o relógio do daemon Docker,
o mesmo dos logs.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_chaos
py -3.10 -B -m cloud360.chaos_proof     # cerca de 3 minutos
```

Os backups ficam em `CLOUD360_LAB_DIR/chaos/backups` (fora do repositório e
do Drive) e são apagados no teardown. O teardown confere que nenhum contêiner
do experimento ficou de pé.

## Resultado

Commit `2f413d8`, árvore limpa: `cloud360-pr25-chaos-8f306518ed72`, 24/24 PASS.

| Experimento | Rollback após | Medida |
| --- | --- | --- |
| Banco pausado (6 s configurados, 7,0 s entre os eventos `pause` e `unpause`) | 7,6 s | 3 tentativas falharam durante a pausa, no máximo 2,1 s entre tentativas. Voltou 0,013 s depois do unpause. 170 escritas confirmadas, nenhuma perdida, nenhuma gravada sem confirmação |
| Pressão de memória | 19,7 s | `OOMKilled`, saída 137, dois reinícios e parada definitiva. Banco vizinho saudável em todas as checagens |
| Restore, um backup | 19,5 s | RTO 10,4 s · RPO 12,3 s · 103 linhas confirmadas perdidas |
| Restore, backup a cada 2 s | 18,2 s | RTO 9,2 s · RPO 2,2 s · 18 linhas confirmadas perdidas |

O RTO quase não muda entre as duas políticas, porque é dominado pela subida
do PostgreSQL e pelo restore. O RPO cai de 12,3 s para 2,2 s: a perda depende
de quanto tempo passou desde o último backup. Com backup a cada 2 s, o RPO
ficou 0,16 s acima do intervalo, por causa do tempo do próprio `pg_dump`. O
critério aceita até o intervalo mais 2 s.

Dashboard 6/6 em desktop e celular, com a seção Chaos
(`cloud360-pr16-ui-e7aba00d38c5`).

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `109275db809a` | FAIL 8/10 | O terceiro ciclo do alocador levou mais que a janela de 45 s até o OOM, e uma verificação usava a chave `status`, que colidia com o parâmetro do registro. A janela passou a 90 s, com a duração de cada ciclo registrada |
| `36e41478e821` | PASS 24/24 | Árvore com alterações |
| `8f306518ed72` | PASS 24/24 | Árvore limpa |

## Relação com as outras provas

Outras falhas já tinham sido provadas e continuam valendo:

- erro e latência injetados no workload, com alertas e AIOps (F13 e PR-15);
- queda de réplica atrás do balanceador (PR-22);
- queda de consumidor no stream (PR-18);
- drift de modelo (PR-21).

Este PR acrescenta as falhas de dependência, memória e perda total de dados, e
o executor comum com raio de impacto.

## Limites

- Backup lógico (`pg_dump`). Restore point-in-time, com arquivamento de WAL,
  baixaria o RPO para quase zero e fica como próximo passo.
- Sem Chaos Mesh nem LitmusChaos: os dois exigem Kubernetes, que este lab não
  usa (F8 pendente).
- O banco tem poucas linhas, e os tempos valem para esta máquina. Com mais
  dados, o RTO cresce com o tamanho do restore.
- A pressão de CPU não foi exercitada. O alocador tem um teto de 0,5 CPU, mas
  nenhum experimento mede o efeito da contenção.
