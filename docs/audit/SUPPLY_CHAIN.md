# Cadeia de suprimentos e endurecimento em runtime · Cloud 360

Gerado por `cloud360/supply_chain.py` · execução `cloud360-supply-chain-f4a9bbde5c43` · status **PASS_WITH_FINDINGS** · commit `c4d946b` com mudanças não commitadas.

Nada foi alterado: pins e runtime ficam como estão; cada achado vira recomendação.

## Endurecimento por serviço (cloud360/labs/compose.yml)

| Serviço | Perfis | Usuário | Faltando |
|---|---|---|---|
| `alertmanager` | observability | image USER nobody | cap_drop_all, cpu_limit, no_new_privileges, pids_limit, read_only |
| `chaos-memory` | chaos | compose | — |
| `chaos-probe` | chaos | compose | cpu_limit |
| `floci-aws` | floci-aws | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `floci-aws-lambda` | floci-aws-lambda | image USER (vazio = root) | cap_drop_all, cpu_limit, no_docker_socket, no_new_privileges, non_root_user, pids_limit, read_only |
| `floci-azure` | floci-azure | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `floci-gcp` | floci-gcp | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `floci-oci` | floci-oci | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `flyway` | migrate | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `grafana` | observability | image USER 472 | cap_drop_all, cpu_limit, no_new_privileges, pids_limit, read_only |
| `haproxy` | loadbalancer | image USER haproxy | cpu_limit, pids_limit |
| `jaeger` | observability | image USER 10001 | cap_drop_all, cpu_limit, no_new_privileges, pids_limit, read_only |
| `k3s` | k8s | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, not_privileged, pids_limit, read_only |
| `k6` | loadtest | image USER 12345 | cap_drop_all, cpu_limit, no_new_privileges, pids_limit, read_only |
| `loki` | observability | image USER 10001 | cap_drop_all, cpu_limit, no_new_privileges, pids_limit, read_only |
| `pg-dbre` | dbre | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `postgres` | data | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `prometheus` | observability | image USER nobody | cap_drop_all, cpu_limit, no_new_privileges, pids_limit, read_only |
| `promtail` | observability | image USER (vazio = root) | cap_drop_all, cpu_limit, no_new_privileges, non_root_user, pids_limit, read_only |
| `redpanda` | data | image USER redpanda | cap_drop_all, cpu_limit, no_new_privileges, pids_limit, read_only |

| Controle | Serviços que atendem |
|---|---|
| read_only | 3/20 |
| cap_drop_all | 3/20 |
| no_new_privileges | 3/20 |
| non_root_user | 10/20 |
| mem_limit | 20/20 |
| cpu_limit | 1/20 |
| pids_limit | 2/20 |
| ports_loopback_only | 20/20 |
| not_privileged | 19/20 |
| no_host_network | 20/20 |
| no_docker_socket | 19/20 |

## SBOM e licenças das imagens

| Imagem | Componentes | Permissiva | Copyleft fraca | Copyleft forte | Copyleft de rede | Desconhecida | Cobertura |
|---|---|---|---|---|---|---|---|
| `floci/floci-az:0.17.0` | 23 | 9 | 3 | 8 | 0 | 3 | completa |
| `floci/floci-gcp:0.13.0` | 23 | 9 | 3 | 8 | 0 | 3 | completa |
| `floci/floci-oci:0.8.0` | 23 | 9 | 3 | 8 | 0 | 3 | completa |
| `floci/floci:2.4.0` | 23 | 9 | 3 | 8 | 0 | 3 | completa |
| `flyway/flyway:10.10.0` | 133 | 7 | 4 | 97 | 0 | 25 | só pacotes do SO |
| `grafana/grafana:12.4.16` | 604 | 13 | 3 | 15 | 0 | 573 | completa |
| `grafana/k6:1.8.3` | 111 | 6 | 1 | 9 | 0 | 95 | completa |
| `grafana/loki:3.7.11` | 372 | 2 | 0 | 3 | 0 | 367 | completa |
| `grafana/promtail:3.6.11` | 423 | 6 | 2 | 81 | 0 | 334 | completa |
| `haproxy:3.0.32-alpine` | 25 | 8 | 2 | 11 | 0 | 4 | completa |
| `jaegertracing/all-in-one:1.76.0` | 174 | 6 | 1 | 9 | 0 | 158 | completa |
| `postgres:16.16-alpine3.24` | 51 | 17 | 1 | 20 | 0 | 13 | completa |
| `prom/alertmanager:v0.35.1` | 236 | 0 | 0 | 0 | 0 | 236 | completa |
| `prom/prometheus:v3.5.5` | 421 | 0 | 0 | 0 | 0 | 421 | completa |
| `python:3.10-slim` | 108 | 25 | 3 | 72 | 0 | 8 | completa |
| `rancher/k3s:v1.34.13-k3s1@sha256:fb940fd33b04fe6894e5c09ca1d976e25a5eb378e2ee49144401d660dd1d306f` | 523 | 0 | 0 | 0 | 0 | 523 | completa |
| `redpandadata/redpanda:v25.3.18` | 117 | 9 | 3 | 94 | 0 | 11 | completa |

## Licenças das dependências Python fixadas

| Pacote | Versão | Licença | Família |
|---|---|---|---|
| `azure-storage-blob` | 12.24.1 | MIT License | permissive |
| `boto3` | 1.40.61 | Apache-2.0 | permissive |
| `botocore` | 1.43.108 | Apache-2.0 | permissive |
| `cryptography` | 50.0.0 | Apache-2.0 OR BSD-3-Clause | permissive |
| `duckdb` | 1.4.2 | MIT License | permissive |
| `google-cloud-firestore` | 2.34.2 | Apache-2.0 | permissive |
| `google-cloud-pubsub` | — | não instalado | unknown |
| `google-cloud-storage` | — | não instalado | unknown |
| `google-cloud-tasks` | 2.26.0 | Apache-2.0 | permissive |
| `jsonschema` | 4.23.0 | MIT | permissive |
| `numpy` | 2.2.6 | BSD License | permissive |
| `pandas` | 2.2.3 | BSD License | permissive |
| `psutil` | 7.0.0 | BSD-3-Clause | permissive |
| `pyarrow` | 22.0.0 | Apache Software License | permissive |
| `pyyaml` | 6.0.3 | MIT | permissive |
| `scikit-learn` | 1.7.2 | BSD-3-Clause | permissive |

## Achados

- floci-aws-lambda: no_docker_socket (profiles ['floci-aws-lambda'])
- k3s: not_privileged (profiles ['k8s'])

## Limites da revisão

- Licenças vêm dos metadados dos pacotes (dpkg/apk/rpm e manifestos de linguagem); arquivos sem metadado e binários estáticos aparecem como 'unknown'. Não é parecer jurídico.
- Expressões 'A OR B' são classificadas pela família mais restritiva citada.
- O índice Java do Trivy não está em cache: JARs podem ficar sem componente no SBOM.
- As imagens são usadas só localmente no laboratório; obrigações de distribuição de GPL/LGPL nascem ao redistribuir a imagem, o que o projeto não faz.
- A revisão de runtime lê o compose do laboratório; contêineres de terceiros já existentes na VPS não são alterados nem inspecionados aqui.
