# PR-15 · Observabilidade, carga, AIOps e registro de plataforma

Laboratório local integrado ao catálogo, ao registro de módulos, ao dashboard e
às ferramentas MCP-ready. Custo em nuvem real: R$ 0. Nenhum comando abaixo usa
credenciais cloud. O `tools/lab.py` remove `AWS_*`, `AZURE_*`, `GOOGLE_*`,
`OCI_*`, `DOCKER_*` e `COMPOSE_*` do ambiente antes de chamar o Docker e exige socket local.

## Componentes

| Peça | Arquivo | Papel |
| --- | --- | --- |
| Telemetria stdlib | `cloud360/telemetry.py` | Counter/Gauge/Histogram com labels por allowlist (máx. 512 séries) e log JSON com campos fixos |
| Workload | `cloud360/workload.py` | API de inferência sintética `lab-scorecard-1.0.0`, contrato `scoring_result.v1`, chaos limitado, bulkhead, tenants fixos |
| Gerador de carga | `cloud360/loadgen.py` | Modelo fechado, perfis smoke → soak, paradas de segurança, Little por etapa |
| Prova de capacidade | `cloud360/capacity_proof.py` | Breakpoint + perfil k6 com workload em processo separado |
| Stack | `cloud360/labs/compose.yml` | Perfis `observability`, `data`, `floci-aws`, `floci-azure`, `floci-gcp`, `loadtest`. Só portas `127.0.0.1` e imagens fixadas |
| Regras e dashboards | `cloud360/labs/observability/` | Recording rules, alertas SLO, Alertmanager → webhook, Loki/Promtail, Grafana como código |
| AIOps | `cloud360/aiops/` | Detectores, forecast, RCA, remediação governada, pipeline e avaliação |
| Receptor de alertas | `cloud360/alert_receiver.py` | Webhook loopback com labels limitados |
| Prova E2E | `cloud360/observability_proof.py` | 18 verificações, do baseline ao teardown |
| Registro | `cloud360/platform.py` + `platform_modules.json` | 26 módulos em 19 camadas, servidos pelo dashboard e pelo MCP local |
| Armazenamento | `tools/storage_manager.py` | Espaço, duplicatas e plano de clone sem apagar nada |
| Auditoria global | `tools/integration_audit.py` | Órfãos, lacunas, constantes duplicadas, pins conflitantes |

## Reproduzir

```powershell
# testes (cloud360 e tools)
py -3.10 -B -m unittest discover -s cloud360/tests
py -3.10 -B -m unittest discover -s tools/tests

# stack: os arquivos vão para D:/Claude Temp/staging/cloud360-labs (nunca G:)
py -3.10 -B -m tools.lab plan observability
py -3.10 -B -m tools.lab up observability
py -3.10 -B -m tools.lab status
py -3.10 -B -m tools.lab down          # só containers do projeto cloud360-lab

# prova E2E completa (sobe e derruba a stack sozinha)
py -3.10 -B -m cloud360.observability_proof --approve-lab-remediation

# capacidade: breakpoint + k6
py -3.10 -B -m cloud360.capacity_proof --scale 0.5 --max-inflight 16

# avaliação AIOps em cenários sintéticos
py -3.10 -B -m cloud360.aiops.evaluation --scenarios 40

# armazenamento e auditoria
py -3.10 -B -m tools.storage_manager report --deep
py -3.10 -B -m tools.integration_audit --markdown docs/audit/INTEGRATION_AUDIT.md
```

Sem `--approve-lab-remediation` a prova fica em `recommend_only`: o AIOps
diagnostica e sugere a ação, mas não executa.

## Traces

O workload envia spans OTLP/HTTP JSON para o Jaeger do lab (`127.0.0.1:14318`).
A raiz `POST /v1/predict` tem filhos `chaos.decide`, `validate_records` e `score`.
O contexto W3C `traceparent` recebido é continuado. A amostragem padrão é 10 %
na CLI e 20 % na prova; traces com erro são sempre exportados. Cada log JSON
traz `trace_id`, e o Grafana abre o trace a partir do log no Loki (campo derivado
`TraceID`). Rodar fora da prova:

```powershell
py -3.10 -B -m tools.lab up observability
py -3.10 -B -m cloud360.workload --otlp-endpoint http://127.0.0.1:14318/v1/traces --trace-sample 0.1
```

Atributos permitidos ficam em `cloud360/tracing.py` (`ATTRIBUTES`). Payloads e
campos de cliente nunca entram em span. O contador `cloud360_trace_spans_total`
mostra spans exportados, descartados (fila cheia) e com falha de envio.

## SLO e alertas

SLO de disponibilidade do `/v1/predict`: 99,9 %. O alerta de queima rápida usa
burn-rate 14,4× em janelas comprimidas (2 min e 30 s) para caber em uma prova
de poucos minutos. Em produção as janelas seriam 1 h e 5 min. Procedimentos e
âncoras: [runbooks SRE](SRE_RUNBOOKS.md).

## Resultados medidos

Valores desta máquina, com workload sintético. Não indicam capacidade de produção.

**Observabilidade + AIOps E2E** · 18/18 PASS em `e99b8b3` (run `6b4d428c68e6`).
Alerta de burn-rate disparou com MTTD de 34,2 s. O AIOps diagnosticou injeção de falha
ativa (confiança 1,0) e executou `clear_fault_injection` com aprovação do
operador. O alerta resolveu com MTTR de 114,0 s, e a verificação de teardown passou.

**Avaliação AIOps** · 40 cenários sintéticos com rótulos conhecidos.

| Detector | F1 |
| --- | --- |
| Isolation Forest | 0,861 |
| EWMA | 0,821 |
| Limiar estático | 0,712 |
| MAD | 0,579 |
| Média móvel | 0,489 |
| z-score | 0,120 |
| Limiar dinâmico | 0,074 |
| Page-Hinkley | 0,043 |

RCA top-1: grafo + tempo 0,975 contra 0,90 só temporal. Forecast em horizonte
curto: o naive teve o melhor MASE (0,556). Aviso de saturação a tempo: Holt
100 %, tendência linear 0 %. O ADWIN entrou depois, no PR-34, em stdlib e
sem `river`: veja [ADWIN e drift](AIOPS_DRIFT.md).

**Capacidade** · uma réplica Python, bulkhead 16, keep-alive HTTP/1.1.
Platô de ~3.400–3.600 req/s. A última etapa saudável foi a de 10 VUs (3.552 req/s, p95 5,19 ms).
Com 20 VUs o bulkhead recusou 10,9 % com 503. O perfil k6 (5 → 20 VUs) passou nos
thresholds: 0,30 % de falhas, p95 8,95 ms, 2.220 req/s.

### Como ler a Lei de Little aqui

O gerador valida cada etapa pela forma interativa N = X·(R+Z). Quando
X·(R+Z)/VUs sai de 0,9–1,1, a etapa é marcada `generator_bound`. Nesse caso,
os threads Python do cliente (GIL compartilhado) não sustentaram a concorrência
configurada, e a etapa não entra no cálculo do joelho. Na rodada de referência,
as etapas de 5, 10 e 20 VUs ficaram consistentes (razões 0,98–0,99); de 40 VUs
em diante, foram limitadas pelo gerador. Para alta concorrência, a referência é o k6.

As tentativas que falharam ficam no índice com a causa: TIME_WAIT de portas
efêmeras com HTTP/1.0, backlog padrão 5, resolução de ~15,6 ms do
`time.monotonic` no Windows e cliente e servidor no mesmo processo.

## Alertas de latência e saturação na prova

Desde `9a0bc9f`, a prova E2E tem 24 verificações. Depois da fase de erros, ela
injeta 800 ms de latência e dispara uma rajada de 12 VUs sem pausa. Em seguida
espera `Cloud360LatencyP95High` (p95 em 30 s acima de 0,5 s por 30 s) e
`Cloud360Saturation` (16 requisições em andamento, perto do limite do bulkhead)
dispararem e chegarem ao Alertmanager. Por fim, remove a carga e o caos e
confirma que os dois alertas resolvem.

Rodada em árvore limpa `cloud360-pr15-obs-8c009836c284` (`9bca93b`): 24/24,
p95 de 0,93 s, os dois alertas em 44,3 s e resolução 66,4 s após a limpeza.
Esses tempos incluem o `for: 30s` das regras e o intervalo de avaliação do
Prometheus. Eles valem para esta máquina.

## Limites conhecidos

- A Customer360 expõe `/metrics` (job `customer360`, porta 8770 com
  `--allow-host host.docker.internal:8770`), mas a prova E2E ainda não a sobe junto.
- Os dez runbooks sem laboratório estão marcados `PROCEDIMENTO`.
- Lacunas da auditoria global (26): ver [INTEGRATION_AUDIT.md](../../audit/INTEGRATION_AUDIT.md).
- `trivy config` dos labs: sem achados no PR-17 ([DBRE/IaC](DBRE_IAC.md)).
