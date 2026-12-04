# PR-32 · Scan de vulnerabilidades das imagens do lab

A F15 pedia scan de imagens. O PR-17 já usava o Trivy, mas só para
configuração (Terraform e Compose). Esta prova analisa as vulnerabilidades de
cada imagem que o lab roda: as 16 do `cloud360/labs/compose.yml` e a
`python:3.10-slim` do workload no k3s. Custo R$ 0.

## Como roda

`cloud360/image_scan.py`:

1. Lê as imagens do Compose, mantendo o digest quando a versão está fixada por
   digest (k3s).
2. Exporta cada imagem com `docker save` para `D:\Claude Temp\staging`, fora do
   Drive.
3. Roda o Trivy 0.75.0 fixado num contêiner com `--network none`,
   `--skip-db-update` e `--offline-scan`, lendo o tarball em modo somente
   leitura. O socket do Docker nunca é montado, e nada é baixado.
4. Apaga cada tarball logo depois do scan.
5. Confere que o digest fixado do k3s bate com a imagem analisada e que o
   Compose não mudou durante a rodada.

Os achados são registrados, não escondidos. A prova não troca nenhuma versão
fixada: trocar uma imagem de terceiros é uma decisão com prova própria (a prova
que usa a imagem precisa rodar de novo). Em 04/12/2026 o dono autorizou a troca
das 10 candidatas; veja "Depois da atualização". A rodada só falha se uma imagem não puder ser
analisada, se o banco de vulnerabilidades faltar ou se os pins mudarem.

Quando o índice Java do Trivy não está no cache, o scan offline não consegue
analisar JARs. Nesse caso a imagem é analisada de novo só com os pacotes do
sistema, e a cobertura reduzida fica registrada na evidência e na tela. Isso
aconteceu com o Flyway.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_image_scan
py -3.10 -B -m cloud360.image_scan   # cerca de 6 minutos
```

## Resultado

O código entrou no commit `3fca938`, e a rodada
`cloud360-pr32-imagescan-d16929473862` rodou em árvore limpa: 21/21 PASS. A
rodada `0b4a1c3e8515` falhou no Flyway por falta do índice Java, o que levou ao
fallback descrito acima, e a `7638e848c806` passou com a árvore alterada.

Banco de vulnerabilidades de 10/11/2026, do cache local. Achados publicados
depois dessa data não aparecem.

| Imagem | Sistema | Críticas (com correção) | Altas |
| --- | --- | --- | --- |
| floci/floci:2.4.0 | Red Hat 9.8 | 0 | 0 |
| floci/floci-az:0.17.0 | Red Hat 9.7 | 0 | 8 |
| floci/floci-gcp:0.13.0 | Red Hat 9.7 | 0 | 8 |
| floci/floci-oci:0.8.0 | Red Hat 9.7 | 0 | 8 |
| flyway/flyway:10.10.0 | Ubuntu 22.04 (só pacotes do sistema) | 0 | 8 |
| grafana/grafana:11.3.1 | Alpine 3.20.3, fora de suporte | 7 (7) | 98 |
| grafana/k6:1.2.3 | Alpine 3.22.1 | 4 (4) | 74 |
| grafana/loki:3.2.1 | Debian 12.7 | 2 (2) | 60 |
| grafana/promtail:3.2.1 | Debian 12.5 | 11 (10) | 135 |
| haproxy:3.0.32-alpine | Alpine 3.24.4 | 0 | 0 |
| jaegertracing/all-in-one:1.62.0 | Alpine 3.20.3, fora de suporte | 4 (4) | 77 |
| postgres:16-alpine | Alpine 3.24.1 | 1 (1) | 55 |
| prom/alertmanager:v0.27.0 | binários estáticos | 2 (2) | 54 |
| prom/prometheus:v2.55.1 | binários estáticos | 2 (2) | 58 |
| python:3.10-slim | Debian 13.7 | 0 | 53 |
| rancher/k3s:v1.33.1-k3s1 | binários estáticos | 4 (4) | 85 |
| redpandadata/redpanda:v24.2.7 | Debian 12.7 | 9 (8) | 259 |

- Total: 46 críticas, 44 com correção disponível, e 1.040 altas.
- Sem achado crítico: Floci (as quatro), HAProxy, Flyway (no que foi analisado)
  e o `python:3.10-slim`.
- 10 imagens são candidatas a uma versão nova. Grafana 11.3.1 e Jaeger 1.62.0
  vêm primeiro, porque o Alpine 3.20 delas já saiu de suporte.

## Depois da atualização (04/12/2026)

O dono autorizou trocar as 10 imagens candidatas. As versões novas entraram no
commit `889e41e`. A rodada `cloud360-pr32-imagescan-8fb6f5976bac` analisou as 17
imagens: 21/21 PASS, com o mesmo banco de vulnerabilidades de 10/11/2026. A
árvore estava alterada por arquivos fora do lab (o teste de conexão AWS ainda
sem commit).

| Imagem | Sistema | Críticas (com correção) | Altas |
| --- | --- | --- | --- |
| floci/floci:2.4.0 | Red Hat 9.8 | 0 | 0 |
| floci/floci-az:0.17.0 | Red Hat 9.7 | 0 | 8 |
| floci/floci-gcp:0.13.0 | Red Hat 9.7 | 0 | 8 |
| floci/floci-oci:0.8.0 | Red Hat 9.7 | 0 | 8 |
| flyway/flyway:10.10.0 | Ubuntu 22.04 (só pacotes do sistema) | 0 | 8 |
| grafana/grafana:12.4.16 | Alpine 3.24.4 | 0 | 2 |
| grafana/k6:1.8.3 | Alpine 3.23.4 | 0 | 20 |
| grafana/loki:3.7.11 | Debian 13.8 | 0 | 0 |
| grafana/promtail:3.6.11 | Ubuntu 24.04 | 0 | 53 |
| haproxy:3.0.32-alpine | Alpine 3.24.4 | 0 | 0 |
| jaegertracing/all-in-one:1.76.0 | Alpine 3.22.2 | 4 (4) | 75 |
| postgres:16.16-alpine3.24 | Alpine 3.24.4 | 1 (1) | 25 |
| prom/alertmanager:v0.35.1 | binários estáticos | 0 | 1 |
| prom/prometheus:v3.5.5 | binários estáticos | 0 | 32 |
| python:3.10-slim | Debian 13.7 | 0 | 53 |
| rancher/k3s:v1.34.13-k3s1 | binários estáticos | 1 (1) | 16 |
| redpandadata/redpanda:v25.3.18 | Debian 13.7 | 1 (1) | 125 |

- Críticas: de 46 para 7, todas com correção disponível. Altas: de 1.040
  para 434. Nenhuma imagem continua com o sistema base fora de suporte.
- Cada prova que usa as imagens novas rodou de novo: observabilidade, BI,
  stream, Flyway, chaos, MLOps, k3s, capacidade, balanceador, tenant e FinOps.
  Os resultados estão em `image_refresh_2026_12_04` no índice de evidências.
- O Jaeger 1.76.0 concentra 4 das 7 críticas. A linha 1.x do Jaeger chegou
  ao fim, e o caminho é o Jaeger 2 (baseado no OpenTelemetry Collector), que
  muda a configuração. Essa troca fica como passo próprio, com a sua prova.

## O que fazer com isso

Este é o lab local, em loopback e descartável, e nada fica exposto. Mesmo
assim, a recomendação é revisar as versões fixadas antes de reaproveitar
qualquer uma dessas imagens fora da máquina, começando por Grafana e Jaeger.
Cada troca precisa da sua prova: observabilidade (PR-15), BI (PR-27), stream
(PR-18) e k3s (PR-29).

## Limites

- Um banco de vulnerabilidades em cache tem data. Antes de uma decisão real,
  atualize o cache (download público, sem conta) e rode a prova de novo.
- O Flyway não teve os JARs analisados.
- O Trivy encontra pacotes conhecidos. Não substitui revisão de configuração
  nem teste de intrusão.
