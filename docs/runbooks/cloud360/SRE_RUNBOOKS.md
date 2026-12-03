# Runbooks SRE · Cloud 360

Procedimentos do laboratório local. As âncoras de cada seção são citadas nas
anotações `runbook` das regras em `cloud360/labs/observability/prometheus/rules/cloud360.yml`.

Cada runbook informa o **estado** da cobertura:

- `ALERTA + PROVA` · regra Prometheus ativa e exercitada pela prova E2E do PR-15;
- `ALERTA` · regra ativa, ainda sem prova de disparo dedicada;
- `PROCEDIMENTO` · passos documentados; não há alerta nem laboratório que gere
  a condição. Precisa de um componente que ainda não existe (Kubernetes, fila, cache).

Todas as ações abaixo valem só para recursos descartáveis do projeto Compose
`cloud360-lab` e para o workload sintético em loopback. Nenhum passo toca a AWS real.

## Triagem comum

1. Confirme o escopo: `py -3.10 -B -m tools.lab status` lista os containers do lab.
2. Abra o Grafana em `http://127.0.0.1:13000` → dashboard **Cloud 360 · SRE**.
3. Consulte o motor AIOps em modo somente recomendação:
   `cloud360.aiops.engine.run_pipeline(prometheus_url, workload_url)` usa
   `mode="recommend_only"` por padrão e devolve detecções, hipóteses de causa
   ranqueadas e a ação sugerida. A prova `cloud360.observability_proof` executa o mesmo pipeline.
4. Logs: Loki (`{service="credit-workload"}`) filtrando pelo `correlation_id`
   da requisição. O `correlation_id` aparece só no corpo do log, nunca em label.
5. Registre o incidente: horário de detecção, impacto no SLO, hipótese, ação,
   verificação. A trilha de auditoria da remediação fica em
   `_private/cloud360/evidence/pr15/audit.jsonl` (encadeada por SHA-256).

## Aplicação indisponível

**Estado** `ALERTA` · `Cloud360WorkloadDown` (`up{job="credit-workload"} == 0` por 30 s).

1. `curl -s http://127.0.0.1:8780/healthz`. Sem resposta → processo parado.
2. Verifique se a porta está ocupada por outro processo (`netstat -ano | findstr 8780`).
3. Reinicie o workload: `py -3.10 -B -m cloud360.workload --port 8780`.
4. Se o Prometheus mostra `up == 0` com o workload respondendo, o problema é o
   caminho `host.docker.internal` → loopback: confirme o `--allow-host
   host.docker.internal:8780` e a resposta 403 no log do workload.
5. Verifique: alerta resolvido no Alertmanager (`http://127.0.0.1:19093`).

## Aumento de erros

**Estado** `ALERTA + PROVA` · `Cloud360ErrorBudgetFastBurn` (burn-rate 14,4× do
SLO de 99,9 % nas janelas comprimidas de 2 min e 30 s).

1. Painel "Taxa de erro" e "Chaos ativo": `cloud360_chaos_active{fault="errors"} == 1`
   indica injeção de falha em curso.
2. `curl -s http://127.0.0.1:8780/v1/chaos` mostra a configuração e o tempo restante.
3. Ação tipada do AIOps: `clear_fault_injection` (DELETE `/v1/chaos`). Em
   `recommend_only` ela só é sugerida. Execução exige `--approve-lab-remediation`.
4. Sem injeção ativa: veja a distribuição de `code` em
   `cloud360_http_requests_total` e os logs `level="error"` no Loki.
5. Verifique: `cloud360:errors:ratio30s` abaixo de 0,1 % e alerta `resolved`.

Prova: execução `6b4d428c68e6` (MTTD 34,2 s, MTTR 114,0 s) no índice de evidências, chave `pr15`.

## Aumento de latência

**Estado** `ALERTA` · `Cloud360LatencyP95High` (p95 em 30 s acima de 500 ms por 30 s).

1. Painel p50/p95/p99. Compare com `cloud360_chaos_active{fault="latency"}`.
2. Latência com `cloud360_inflight_requests` no teto → ver [saturação](#saturação-de-cpu).
3. Latência sem saturação e sem chaos → verificar o host (CPU do Docker Desktop,
   antivírus varrendo `G:`) e repetir a medição com `loadgen --profile baseline`.
4. Verifique: p95 abaixo do limiar por 5 min.

## Saturação de CPU

**Estado** `ALERTA` · `Cloud360Saturation` (14 ou mais requisições em curso, ou
recusas `saturated` no último minuto, por 30 s; limiar calibrado para o bulkhead padrão de 16).

1. `cloud360_rejected_total{reason="saturated"}` crescendo confirma que o
   bulkhead (`--max-inflight`) está recusando requisições com 503.
2. Capacidade medida por réplica (uma instância Python, bulkhead 16): ~3.500 req/s
   até 10 VUs. Acima de 20 VUs o bulkhead recusa cerca de 10 % das requisições.
   Fonte: `capacity_proof` no índice `pr15`.
3. Opções: reduzir a carga de entrada, aumentar `--max-inflight` (troca recusa
   por latência) ou subir mais réplicas. `replicas_needed` do módulo de forecast
   estima o número a partir da previsão de demanda.
4. Verifique: in-flight abaixo de 70 % e `rejected_total` estável.

## Vazamento de memória

**Estado** `PROCEDIMENTO`. O cAdvisor do perfil `observability` do repositório
`enterprise-automation` expõe memória por container. O lab Cloud 360 ainda não coleta essa métrica.

1. Tendência crescente de `container_memory_working_set_bytes` sem queda após GC.
2. Use o forecast `time_to_threshold` sobre a série para estimar quando o
   `mem_limit` do serviço será atingido.
3. Reinicie o container afetado (`docker compose -p cloud360-lab restart <svc>`)
   e abra investigação com dump de heap da aplicação.

## OOMKilled

**Estado** `PROCEDIMENTO`. Requer Kubernetes (k3s/kind), ainda não incluído no lab.

1. `kubectl describe pod` → `Last State: Terminated, Reason: OOMKilled`.
2. Compare o uso real com `resources.limits.memory` (o KRR do Robusta recomenda valores).
3. Ajuste o limite ou corrija o consumo. Não aumente o limite sem medir o uso.

## CrashLoopBackOff

**Estado** `PROCEDIMENTO`. Requer Kubernetes.

1. `kubectl logs --previous <pod>` para a falha da última execução.
2. Separe causas de configuração (variável, secret, probe) de causas de código.
3. Se a falha começou com um deploy, aplique [falhas de deploy](#falhas-de-deploy).

## Fila acumulada

**Estado** `PROCEDIMENTO`. O perfil `data` sobe Redpanda (porta 19092), mas ainda não há métrica de lag no lab.

1. Medir o lag do consumer group (`rpk group describe <grupo>`).
2. Distinguir produção acima do normal de consumo parado.
3. Escalar consumidores até o número de partições. Acima disso, reparticionar.

## Banco saturado

**Estado** `PROCEDIMENTO`. O PostgreSQL do perfil `data` (porta 15432) ainda não tem exporter.

1. `pg_stat_activity`: conexões ativas, `wait_event`, consultas longas.
2. `pg_stat_statements` para as consultas mais caras.
3. Encerrar consultas descontroladas só no lab. Em produção, aplicar índice ou limitar o pool.

## Disco cheio

**Estado** `PROCEDIMENTO`. `tools/storage_manager.py report` mostra o espaço por disco e o uso do Docker.

1. Rode `py -3.10 -B -m tools.storage_manager report --deep`.
2. Liste o que pode ser recuperado (`docker system df`), sem remover nada
   automaticamente. Remoção de imagens, volumes ou caches exige autorização do dono.
3. Os dados do lab ficam em `D:/Claude Temp/staging/cloud360-labs` e são
   recriados por `tools.lab stage`.

## Cache indisponível

**Estado** `PROCEDIMENTO`. O lab ainda não tem cache (Redis/Valkey).

1. Confirmar que a aplicação degrada para a fonte primária em vez de falhar.
2. Observar o aumento de latência e de carga no banco durante a falha.
3. Restaurar o cache e verificar a taxa de acerto.

## Falhas de deploy

**Estado** `PROCEDIMENTO`. GitOps/ArgoCD ainda não está no lab.

1. Correlacionar o início dos erros com o horário do deploy (o RCA do AIOps
   ordena hipóteses por grafo de dependência e precedência temporal).
2. Rollback para a última versão saudável antes de investigar.
3. Registrar o SHA ruim e o motivo no histórico.

## Falhas de modelos

**Estado** `PROCEDIMENTO`. O manifesto RiskCredit → Credit Score (PR-09)
valida hashes e paridade, mas não há serving monitorado no lab.

1. Conferir o manifesto e o SHA-256 dos artefatos (`cloud360/model_manifest`).
2. Comparar com a última versão promovida. A promoção está bloqueada sem aprovação manual.
3. Voltar para a versão anterior do manifesto.

## Degradação de inferência

**Estado** `PROCEDIMENTO` com sinal parcial. O workload exporta
`cloud360_inference_total{risk_band}`. Mudança brusca na distribuição de bandas sinaliza drift.

1. Comparar a distribuição atual de `risk_band` com a de referência.
2. Separar drift de dados (entrada mudou) de falha do modelo (mesma entrada, saída diferente).
3. Monitoramento estatístico (Evidently) entra no laboratório MLOps, ainda pendente.
