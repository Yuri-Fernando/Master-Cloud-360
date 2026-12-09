# ☁️ Master Cloud 360 — plataforma multicloud de provas reproduzíveis: AWS, Azure, GCP e OCI do emulador local à nuvem real, com dados, MLOps, risco de crédito e AIOps

### Python · Terraform · AWS (EKS · ECR · Lambda · API Gateway · DynamoDB · SQS · S3) · Azure (Databricks · Unity Catalog · Data Factory · Functions · Blob) · Google Cloud (Cloud Run · GCS · Pub/Sub) · OCI (Object Storage · Queue · VPS ARM64) · Floci · Spark 3.5 · Delta Lake 3.2 · DuckDB · PostgreSQL 16 · Redpanda · Kubernetes (k3s) · ArgoCD · Helm · HAProxy · Prometheus · Loki · Grafana · Jaeger · k6 · Trivy · XGBoost · SHAP · MCP · GitHub Actions

[![cloud360-ci](https://github.com/Yuri-Fernando/Master-Cloud-360/actions/workflows/cloud360-ci.yml/badge.svg)](.github/workflows/cloud360-ci.yml)
[![platform-floci](https://github.com/Yuri-Fernando/Master-Cloud-360/actions/workflows/platform-floci.yml/badge.svg)](.github/workflows/platform-floci.yml)
![testes](https://img.shields.io/badge/testes-437%20%2B%2010%20OK-0a8a0a)
![módulos](https://img.shields.io/badge/m%C3%B3dulos-49%20integrados-2a78d6)
![catálogo](https://img.shields.io/badge/servi%C3%A7os%20com%20prova-161%2F232-2a78d6)
![nuvens reais](https://img.shields.io/badge/nuvens%20reais-AWS%20%C2%B7%20Azure%20%C2%B7%20GCP%20%C2%B7%20OCI-ff9900)
![vitrine](https://img.shields.io/badge/vitrine%20Oracle-26%2F26-0a8a0a)
![de-lab](https://img.shields.io/badge/DE%20Lab-16%2F16%20%2B%20Databricks%20real%205%2F5-0a8a0a)
![custo](https://img.shields.io/badge/custo%20real-cr%C3%A9ditos%20e%20free%20tier-c8742a)
![versão](https://img.shields.io/badge/vers%C3%A3o-v0.5.0-4a5563) ![license](https://img.shields.io/badge/license-MIT-4a5563)

📊 **[Vitrine pública somente leitura (VPS Oracle Always Free)](https://agentes.tail8b567b.ts.net:8443/)** ·
[DE Lab](https://agentes.tail8b567b.ts.net:8443/#delab) · [Crédito](https://agentes.tail8b567b.ts.net:8443/#credito) ·
[Nuvens](https://agentes.tail8b567b.ts.net:8443/#nuvens) · [API `/api/v1/overview`](https://agentes.tail8b567b.ts.net:8443/api/v1/overview)

<p align="center">
  <a href="docs/evidence/cloud360/oracle/oracle-showcase-top-desktop.png"><img src="docs/evidence/cloud360/oracle/oracle-showcase-top-desktop.png" width="100%" alt="Multicloud Command Center na vitrine Oracle"></a><br>
  <sub>Multicloud Command Center servido pela vitrine pública na VPS Oracle (ARM64): cada item classificado como real ativo, desligado após validação, evidência histórica, emulado, simulado ou sob demanda</sub>
</p>

## Status

🟡 **Em desenvolvimento — Cloud 360 consolidado localmente (49 módulos, 437 + 10 testes) e validado em quatro nuvens
reais em sessões curtas, todas destruídas com verificação; vitrine pública permanente na Oracle.**
A sequência local planejada está concluída. O MCP chegou ao estado de pronto e foi testado na AWS real em modo somente
leitura; as sessões reais de AWS, Google Cloud e Azure foram usadas e destruídas, e na nuvem permanecem só a vitrine
Oracle e o backup externo dela. Ficam em aberto as decisões do autor (Yuri), registradas em
[prontidão MCP](docs/audit/MCP_READINESS.md) e [OWNER_DECISIONS](docs/labs/credit_risk/OWNER_DECISIONS.md).

| Área | Estado | Evidência |
|---|---|---|
| Plataforma AWS (v0.1–v0.4) | ✅ alvo duplo Floci/AWS, 2 sessões reais desmontadas | e2e 13/13 local e 18/18 na AWS real · [sessão real](docs/AWS_REAL_SESSION.md) |
| Floci multicloud (AWS, Azure, GCP, OCI) | ✅ data plane e control plane locais | [matriz Floci](docs/audit/FLOCI_SERVICE_MATRIX.md) · catálogo 161/232 serviços com prova |
| Catálogo, inventário e matriz de mercado | ✅ | 232 serviços · 62 capacidades · 33/62 com prova local · [matriz](docs/market/CLOUD360_MARKET_MATRIX.md) |
| Dados (Bronze/Silver/Gold, CDC, stream, DBRE) | ✅ local | PR-06 a PR-18 · [runbooks](docs/README.md) |
| Observabilidade, carga e AIOps | ✅ local + VPS real só leitura | E2E 18/18 (MTTD 30,2 s, MTTR 105,5 s) · [runbook](docs/runbooks/cloud360/OBSERVABILITY_AIOPS.md) |
| Labs de plataforma (serverless, k3s, LB, multi-tenant, chaos, FinOps, BI, RAG, MLOps) | ✅ local | PR-19 a PR-34 · [status](docs/progress/CLOUD360_STATUS.md) |
| Nuvens reais ao mesmo tempo (08/12/2026) | ✅ desligadas após validação | AWS 12/12 · Cloud Run 15/15 · Azure Functions 13/13 · chave `clouds_live_2026_12_08` |
| Vitrine pública Oracle | ✅ **no ar** | 26/26 · restore fora da VPS 16/16 · [runbook](docs/runbooks/cloud360/ORACLE_SHOWCASE.md) |
| Credit Risk Lifecycle Lab | ✅ PASS_WITH_FINDINGS | E00–E13 · [laboratório](docs/labs/credit_risk/README.md) |
| Azure & Databricks Engineering Lab | ✅ local 16/16 + Azure real 5/5 | Databricks Premium + Unity Catalog + ADF · [sessão](docs/labs/de_lab/AZURE_REAL_SESSION.md) |
| Auditorias | ✅ PASS_WITH_FINDINGS | integração sem lacunas abertas · 0 segredos · [capacidades](docs/audit/CAPABILITY_AUDIT.md) |
| MCP com as contas reais | ✅ pronto e testado na AWS real (somente leitura, MFA); sessões reais encerradas | 8 + 16 ferramentas lendo a conta · [MCP](mcp/README.md) · [prontidão](docs/audit/MCP_READINESS.md) |

---

## Descrição / Contexto

**Master Cloud 360** é o repositório de orquestração (Master) do meu ecossistema de portfólio. Ele não reescreve os
produtos: integra repositórios existentes (Argus, RetentIQ, ThemisAI, OmniMind, RiskCredit, Credit Score) por
**contratos versionados** e **pins de commit**, e transforma cada capacidade de nuvem em uma **prova reproduzível**:
um comando que roda, verifica o próprio resultado, limpa o que criou e grava um registro com hash num índice de
evidências.

O projeto nasceu como **AWS Project** (v0.1–v0.4, novembro de 2026): uma plataforma AWS com a mesma IaC em dois alvos,
o emulador local [Floci](https://github.com/floci-io/floci) e uma conta AWS Free Plan real. A partir de 23/11/2026 ele
virou o **Master Cloud 360**: o mesmo princípio estendido para Azure, Google Cloud e Oracle Cloud, mais engenharia de
dados, MLOps, risco de crédito, observabilidade, AIOps, FinOps e uma vitrine pública. O repositório foi renomeado de
`AWS-Project` para `Master-Cloud-360` em dezembro de 2026; o histórico de commits é o mesmo.

Três regras atravessam tudo:

- **Custo zero por padrão.** Toda prova tem um alvo local (Floci, contêiner sem rede, Compose em loopback). A nuvem
  real só entra em sessões curtas, autorizadas uma a uma, pagas com crédito ou free tier, e destruídas com verificação.
- **Nível de prova explícito.** Cada resultado diz se é real, emulado, equivalente semântico, mock ou só documentado.
  Uma prova emulada nunca é apresentada como serviço gerenciado.
- **Nada é aprovado artificialmente.** Falhas ficam no índice ao lado da execução que passou; modelos pendentes
  continuam pendentes.

---

## 🧭 Origem do Projeto

1. **AWS Project (novembro de 2026).** Um curso de DevOps na nuvem foi transcrito e cruzado com os meus repositórios.
   Conclusões que definiram a primeira fase: o Free Plan da AWS apaga dados ao expirar, então a persistência fica fora
   da AWS; Managed Grafana com Identity Center converte a conta em paga; quase todo o curso roda num emulador local.
   Resultado: IaC própria com alvo duplo Floci/AWS, EKS com GitOps e duas sessões reais desmontadas no mesmo dia.
2. **Auditoria F0 (23/11/2026).** Antes de codar o Cloud 360, a baseline `f26489b` (v0.4.0) foi inventariada
   ([BASELINE_AS_BUILT](docs/audit/BASELINE_AS_BUILT.md)): o que era prova emulada, o que era execução real anterior e o
   que só existia em documento. O material de entrada (especificações, adendos, catálogo de vagas) foi tratado como
   dado não confiável, reconhecido por SHA-256 com `tools/context_ingest.py` e mantido fora do Git.
3. **Conclusões que definiram o Cloud 360:**
   1. um emulador por nuvem (Floci AWS, Azure, GCP e OCI) permite provar SDKs, contratos e teardown sem conta;
   2. cada capacidade precisa de código, teste, rota no dashboard, ferramenta MCP e evidência indexada; uma auditoria
      global falha quando qualquer ligação some;
   3. a nuvem real é uma etapa final por provedor, nunca o lugar de desenvolver.
4. **Fases com gates de evidência:** Floci → SDK/APIs → catálogo e inventário → dashboard → integrações autorais → MCP.
   Cada PR (PR-00 a PR-34) fecha com testes, prova registrada e próximo passo no
   [arquivo mestre](docs/progress/CLOUD360_MASTER.md).
5. **Laboratórios temáticos (dezembro de 2026):** o Credit Risk Lifecycle Lab (08/12) consolidou a trilha de risco de
   crédito, e o Azure & Databricks Engineering Lab (09/12) consolidou a trilha de engenharia de dados, com uma sessão
   real em Azure Databricks.

---

## 🎯 Objetivo

- Provar capacidades de AWS, Azure, Google Cloud e OCI com SDKs reais contra emuladores locais, com teardown verificado.
- Manter um catálogo canônico de serviços e capacidades em que cada item tem nível de prova declarado.
- Integrar produtos autorais por contratos JSON Schema (`customer_activity.v1`, `model_manifest.v1`,
  `scoring_result.v1`, `governance_decision.v1` e os contratos `credit_*`).
- Operar dados ponta a ponta: eventos → Bronze/Silver/Gold → Customer360, com CDC, replay, stream e restore.
- Governar modelos: manifesto com hashes, registro assinado, gate, shadow, canary, rollback, drift e SHAP.
- Observar, testar carga e diagnosticar incidentes (AIOps) com métricas, logs e traces reais.
- Publicar tudo num painel com API de leitura, MCP somente leitura e vitrine pública sem custo.
- Validar na nuvem real em sessões curtas, autorizadas, registradas e destruídas.

---

## 🔬 Linha de Desenvolvimento

Platform engineering multicloud (Terraform com alvo duplo, Compose por perfis, k3s, GitOps), engenharia de dados
(medallion, CDC, streaming com watermark, Delta time travel, formatos, performance Spark, DBRE PostgreSQL, NoSQL por
padrão de acesso), orquestração (ADF, Databricks Workflows e Asset Bundles), governança (Unity Catalog, LGPD/PII,
auditoria encadeada), MLOps e risco de crédito (WoE/IV, calibração, PSI, labels atrasados, SHAP, perda esperada,
Vasicek, challenger e rollback), SRE (SLO, burn-rate, MTTD/MTTR, capacity planning pela Lei de Little, chaos com RPO/RTO),
AIOps (detecção, previsão, RCA, ADWIN, self-healing com aprovação), FinOps (custo por arquitetura, tenant e inferência),
segurança de cadeia de suprimentos (SBOM, Trivy offline, licenças) e agentes com MCP.

---

## 🏗️ Arquitetura

### Sistema

```text
                         Claude Code / agentes ──MCP stdio (somente leitura)──► cloud360/mcp_readonly.py
                                    │
 Master Cloud 360 ──────────────────┼──────────────────────────────────────────────────────────────────────┐
  ├─ ecosystem/repos.json (pins)    │                                                                      │
  ├─ contracts/*.schema.json        ▼                                                                      │
  ├─ cloud360/ ──► provas ──► índice de evidências (docs/evidence/cloud360/index.json, SHA-256 por run)    │
  │     │                                   │                                                              │
  │     ├─ provider adapters ──► Floci AWS · Floci Azure · Floci GCP · Floci OCI   (loopback, R$ 0)        │
  │     ├─ dados ──► RetentIQ → Pub/Sub/Redpanda → Argus Bronze → Silver → Gold → Customer360              │
  │     │            DuckDB (CDC) · PostgreSQL 16 (DBRE) · Spark 3.5 + Delta 3.2 (contêiner sem rede)      │
  │     ├─ modelos ──► RiskCredit (pins) → model_manifest.v1 → Credit Score · registro MLOps · RAG         │
  │     ├─ labs ──► serverless · k3s · HAProxy · multi-tenant · chaos · FinOps · BI · mercado              │
  │     ├─ observabilidade ──► Prometheus · Alertmanager · Loki · Grafana · Jaeger ──► AIOps               │
  │     └─ deploy real (sob autorização) ──► AWS Lambda · Cloud Run · Azure Functions · Azure Databricks   │
  │                                                                                                        │
  ├─ cloud360/platform.py + dashboard.py ──► API /api/v1/* + UI (Multicloud Command Center) ◄──────────────┘
  │                                           │
  │                                           └─ showcase export (snapshot congelado + varredura de vazamento)
  │                                                    └─► VPS Oracle Always Free (ARM64): Compose isolado,
  │                                                        Tailscale Funnel HTTPS, Prometheus/Loki/Grafana existentes
  └─ platform/ + gitops/ (fase AWS v0.4): Terraform 00→06 ──► Floci (free) | AWS (real) ──► EKS + ArgoCD
```

### Camadas e módulos

O registro [`cloud360/platform_modules.json`](cloud360/platform_modules.json) declara 49 módulos em 15 camadas. Cada
módulo lista código, testes, rotas, ferramentas MCP, métricas, evidências e ambientes; a
[auditoria de integração](docs/audit/INTEGRATION_AUDIT.md) falha quando algum desses itens deixa de existir.

| Camada | Módulos | Estado |
|---|---|---|
| Catálogo de capacidades | catálogo v2 canônico, matriz de mercado | testado localmente |
| Inventário de recursos | inventário por SDK, registros históricos da AWS real | emulador · histórico real |
| Sandbox | sandbox Floci (AWS, Azure, GCP, OCI), chaos lab, runtime de laboratório | emulador · local |
| Adaptadores de provedor | storage (S3, Blob, GCS, OCI), Pub/Sub, OCI Queue, SQS/DynamoDB, varredura multicloud, nuvens ao vivo | emulador · E2E real |
| Integração de dados | customer activity, Customer360, stream integrado, CDC DuckDB, PostgreSQL DBRE, **DE Lab** | local · Azure real |
| IaC | PostgreSQL/RDS fail-closed no Floci, pipeline de CI | emulador · local |
| Gestão de modelos | manifesto RiskCredit → Credit Score, registro MLOps, RAG governado, **Credit Risk Lab** | local |
| Segurança e política | gate Themis (PII/LGPD), scan de imagens Trivy offline | local |
| MCP | MCP local somente leitura, perfis MCP históricos free/real | local · conexão real pendente |
| Dashboard | Multicloud Command Center, BI, vitrine Oracle | local · E2E real |
| Observabilidade | telemetria stdlib, tracing W3C/OTLP, stack Prometheus/Loki/Grafana/Jaeger | local |
| Workload | workload de inferência, serverless, balanceamento, k3s, multi-tenant, gerador de carga | local |
| FinOps | lab FinOps, gerenciador de armazenamento | local |
| AIOps | CloudOps Intelligence (detecção, previsão, RCA, self-healing), drift ADWIN | local · VPS real só leitura |
| Integração Jarvis | registro de plataforma, ingestão de contexto, workspace de referências, pins do ecossistema | local |

### Fase AWS (v0.1–v0.4)

<p align="center">
  <a href="docs/architecture/argus-platform.svg"><img src="docs/architecture/argus-platform.png" width="100%" alt="Arquitetura da Argus Platform"></a><br>
  <sub>Plataforma AWS da fase v0.4: o que fica fora da AWS (orquestração, GitHub, emulador, disco local) e o que existiu na conta real · <a href="docs/architecture/argus-platform.svg">versão vetorial</a></sub>
</p>

| Módulo | Função | Teste |
|---|---|---|
| `platform/terraform/00…06` | stacks com `var.aws_endpoint` (null = AWS real) | `lab.py up/plan/down`, CI `platform-floci` |
| `repos/enterprise-automation` | módulos `networking`, `iam`, `eks` (submodule) | `validate` + apply no Floci |
| `gitops/gen.py` + `apps.json` | manifests Kustomize (base + overlays `floci`/`aws`) e ApplicationSet | `kubectl kustomize`, deploy |
| `platform/images/*` | Dockerfiles enxutos por app (contexto = clone fixado) | `images/smoke.py` (6/6) |
| `contracts/` | JSON Schemas entre repositórios | `e2e.py`, `contracts/validate.py` |

---

## ☁️ O sistema das nuvens

Cada provedor tem três níveis possíveis, e o painel mostra em qual deles cada item está.

| Nível | O que é | Custo |
|---|---|---|
| **Emulado** | SDK oficial do provedor contra o emulador Floci em loopback, com criação, uso, verificação e remoção | R$ 0 |
| **Real, desligado após validação** | a mesma prova contra a conta real, numa sessão curta autorizada, destruída e verificada | crédito ou free tier |
| **Real ativo** | só a vitrine Oracle Always Free, permanente e somente leitura | R$ 0 |

| Nuvem | Emulado (Floci, loopback) | Real |
|---|---|---|
| **AWS** | S3, SQS (DLQ, FIFO, long polling), DynamoDB (GSI, condicional, lock otimista, transação), Lambda (runtime oficial via RIE), IAM, EKS (k3s), ECR, RDS/PostgreSQL por Terraform fail-closed; varredura de 19 serviços | **11–12/11/2026:** VPC, EKS 1.33, ECR, Pod Identity, ArgoCD puxando do GitHub, ALB com HTTPS, Lambda + DynamoDB, e2e 18/18, US$ 0,86 em créditos (fatura US$ 0,00). **08/12/2026:** Lambda + HTTP API, 12/12, destruída |
| **Azure** | Blob Storage; varredura de serviços do catálogo; Azure Functions por host local | **08/12/2026:** Azure Functions Consumption, 13/13, destruída. **09/12/2026:** Azure Databricks Premium + Unity Catalog + Data Factory com Managed Identity, job 5/5 e pipeline Succeeded, destruída com 0 recursos |
| **Google Cloud** | Cloud Storage (REST), Pub/Sub (gRPC: tópico, assinatura, publicação, leitura, ACK) | **08/12/2026:** Cloud Run privado, 15/15, destruído. **09/12/2026:** inventário só de leitura sem recurso residual e projeto do laboratório excluído (faturamento desligado) |
| **Oracle Cloud** | Object Storage, Queue com DLQ, inventário OCI | **desde 08/12/2026:** vitrine pública na VPS Always Free (VM.Standard.A1.Flex ARM64, `sa-saopaulo-1`), 26/26 |

Regras das sessões reais, todas registradas no [log de decisões](docs/progress/CLOUD360_DECISION_LOG.md): autorização
explícita por provedor e por operação; nada que tire a conta do plano gratuito (sem Organizations, Control Tower,
Managed Grafana, conversão para Pay-as-you-go ou remoção de spending limit); state e dados fora da nuvem; export e
backup local antes do destroy; verificação de que nada ficou para trás.

### Tecnologias do 360, onde aparecem e como são provadas

| Tecnologia | Onde é usada | Prova |
|---|---|---|
| **Floci** (emulador AWS/Azure/GCP/OCI) | sandbox, adaptadores, inventário, IaC, serverless | PR-02, PR-03, PR-20, PR-31, varredura multicloud |
| **Terraform** | stacks AWS 00–06, PostgreSQL/RDS, serverless AWS | `plan` sem mudanças, IaC 14/14, apply/destroy no Floci e na AWS |
| **Kubernetes (k3s), ArgoCD, Kustomize, Helm** | EKS emulado e real, Lab C | ArgoCD 8/8 Synced do GitHub; rollout quebrado contido, HPA 3 → 6 (19/19) |
| **AWS Lambda, Cloud Run, Azure Functions** | Lab A serverless: um núcleo de scoring em três adaptadores | 20 PASS + 1 SKIP local; 12/12, 15/15 e 13/13 nas nuvens reais |
| **Redpanda / Pub/Sub** | stream RetentIQ → Argus | reentrega após NACK, dedup, quarentena de schema (PR-06, PR-18) |
| **DuckDB** | referência incremental CDC | carga, update, tombstone, evento atrasado, rollback atômico (PR-13) |
| **PostgreSQL 16 + Flyway** | DBRE, BI, equivalente OSS de NoSQL | migração/rollback, restore de 40.000 linhas com SHA-256 idêntico; DBRE 12/12 |
| **Spark 3.5.3 + Delta 3.2.1** | medallion, streaming, time travel, performance | contêiner `--network none`, DE Lab 16/16 |
| **Azure Databricks + Unity Catalog** | sessão real do DE Lab | job 5/5: MERGE CDC, DELETE → RESTORE, GRANT visível no `information_schema` |
| **Azure Data Factory** | orquestração real do job Databricks | atividade `DatabricksJob` com Managed Identity, Succeeded em 559,7 s |
| **Prometheus, Alertmanager, Loki, Grafana, Jaeger** | observabilidade local e na VPS | burn-rate com MTTD 30,2 s e MTTR 105,5 s; traces e log → trace (20/20) |
| **k6 + gerador stdlib** | capacidade e Lei de Little | 6/6 |
| **HAProxy** | balanceamento e multi-tenant | failover sem erro; quotas 50/150/400 req/s; vizinho barulhento contido |
| **XGBoost, SHAP, scikit-learn** | RiskCredit e família sintética | métricas reproduzidas com \|Δ\| < 1e-6, paridade golden 25/25 |
| **Trivy (offline), SBOM** | cadeia de suprimentos | 17 imagens; críticas 46 → 7 após atualização |
| **MCP (stdio, SDK Python 2.2.0)** | interface de leitura para agentes | ciclo de vida do protocolo, rejeição fora da interface |
| **Tailscale Funnel** | HTTPS público da vitrine sem abrir portas | 26/26 |
| **GitHub Actions** | `cloud360-ci` (suíte e gates offline) e `platform-floci` (stacks no Floci) | `cloud360-ci` verde; `platform-floci` verde até 12/11/2026 e em falha desde 09/12/2026 |

---

## ⚙️ Funcionamento

1. **Contexto.** `tools/context_ingest.py scan/diff` reconhece por hash o material novo na raiz e nos inboxes, como dado
   não confiável. `tools/repos.py` e `tools/repo_pins.py` materializam os repositórios do ecossistema nos commits
   fixados.
2. **Prova.** Cada capacidade tem um módulo `*_proof.py` que faz preflight (Docker, CPU, RAM, disco, lock do
   laboratório), executa, verifica, limpa e grava um JSON com `run_id`, status, checks, commit e hash dos artefatos.
3. **Registro.** O run entra no índice [`docs/evidence/cloud360/index.json`](docs/evidence/cloud360/index.json) com
   SHA-256. Falhas também entram. Os artefatos completos ficam no workspace local.
4. **Visão.** `cloud360/platform.py` lê só evidência conferida (hash e caminho esperados) e entrega as visões
   consolidadas; se o hash não bate, a rota responde `EVIDENCE_INVALID` em vez de mostrar números.
5. **Painel e MCP.** `cloud360/dashboard.py` serve `/api/v1/*` e a UI; `cloud360/mcp_readonly.py` expõe as mesmas
   visões por MCP somente leitura.
6. **Vitrine.** `cloud360.showcase export` congela as rotas num snapshot com varredura de vazamentos;
   `tools/oracle_showcase.py deploy` publica na VPS e verifica 26 itens (contêiner endurecido, loopback, Prometheus,
   Loki, Grafana, Funnel, contêineres existentes intactos).
7. **Auditoria.** `tools/integration_audit.py`, `tools/capability_audit.py`, `tools/market_matrix.py` e
   `tools/reproof_all.py` conferem ligações, segredos, artefatos e reexecutam as provas.

```text
material novo ─► context_ingest ─► prova (*_proof.py) ─► JSON + SHA-256 ─► índice de evidências
                                                                   │
            auditorias ◄── platform.py (só evidência conferida) ◄──┘
                                   │
               dashboard /api/v1 + UI ── MCP somente leitura ── showcase export ─► VPS Oracle (HTTPS público)
```

---

## 💳 Histórico do RiskCredit e do risco de crédito

O risco de crédito atravessa o projeto desde a primeira versão, sempre com dados públicos ou sintéticos.

| Quando | Etapa | O que foi provado |
|---|---|---|
| 06–07/11/2026 | **Treino no EKS emulado** | job `riskcredit-train` no cluster; champion XGBoost, ganho de Gini 0,034, 8 artefatos com manifesto sha256 |
| 11/11/2026 | **Treino no EKS real** | 49,6 s, 8 artefatos publicados no S3 via Pod Identity, sem chaves |
| 11/11/2026 | **Credit Score serverless real** | API Gateway + Lambda (modelo `v3-20260929`) + DynamoDB: PD 0,235, faixa D, HTTP 200 |
| 30/11/2026 | **PR-09 · manifesto** | `model_manifest.v1`: 8 objetos, 6 arquivos compartilhados, paridade de inferência com diferença máxima 0; card mantido em `PendingManualApproval` |
| 03/12/2026 | **PR-21 · Lab E MLOps** | registro assinado, recusas, gate, shadow, canary, rollback e drift PSI na família sintética `lab-scorecard` (26/26) |
| 08/12/2026 | **Credit Risk Lifecycle Lab** | E00–E13 offline com rede bloqueada, três execuções PASS_WITH_FINDINGS |
| 09/12/2026 | **Resolução P0** | maldição do vencedor medida, serving isolado, patch local preparado e não aplicado |
| 09/12/2026 | **Ponte Gold → crédito** | o Gold do DE Lab alimenta o laboratório de crédito (11/11 checks) |

**Credit Risk Lifecycle Lab.** Ciclo de vida de um modelo **já implantado**: avaliação do modelo congelado, labels
atrasados, drift, SHAP, impacto financeiro, governança, challenger e rollback. Dois objetos nunca se misturam:

- o **champion público do RiskCredit** (UCI Taiwan 2005, PD do mês seguinte) fica só em avaliação offline,
  `PendingManualApproval`, risco HIGH, e é recusado pelo registry;
- a **família sintética `lab-scorecard`** (PD de 12 meses) é a única servida, aprovada por identidade de laboratório,
  promovida e revertida.

| Cenário | Resultado | O que ensina |
|---|---|---|
| E00 baseline congelado | PASS_WITH_FINDINGS | métricas reproduzidas com \|Δ\| < 1e-6; achados de desenho, não de execução |
| E01 covariate drift | PASS | PSI alertou e a AUC não caiu: investigar população, não retreinar |
| E02 concept drift | PASS | PSI verde com AUC caindo: estabilidade de população não prova estabilidade do modelo |
| E03 calibração | PASS | recalibrar corrigiu o nível sem mexer na ordem |
| E04 contrato de features | PASS | contrato falha fechado; paridade golden detecta serving skew |
| E05 labels atrasados | PASS | antes da maturidade, só PSI e qualidade; recomputo idempotente |
| E06 leakage temporal | PASS | o modelo bom demais era vazamento, barrado antes do treino |
| E07 SHAP sob deslocamento | PASS | comparar explicações exige mesmo modelo, escala e background |
| E08 fairness | PASS_WITH_FINDINGS | proxy moderado sem alerta, proxy forte exige revisão humana |
| E09 impacto financeiro | PASS_WITH_FINDINGS | cutoff ótimo depende de margem, custo e capital |
| E10 challenger e shadow | PASS | gate, shadow e aprovação independente funcionaram |
| E11 rollback e registry | PASS | registry falhou fechado em todos os ataques; rollback com trilha encadeada |
| E12 latência e custo do SHAP | PARTIAL | serving isolado mede p50 16,6 ms e p95 19,4 ms em 1 CPU, sem fila nem SLO de produção |
| E13 reprodutibilidade | PASS | resultado reprodutível a partir dos pins e seeds |

Achados da resolução P0 ([P0_RESOLUTION](docs/labs/credit_risk/P0_RESOLUTION.md)): o otimismo médio do vencedor ao
escolher o champion com métricas do teste foi 0,0009 de AUC (p95 de 0,025, 6 candidatos × 30 divisões); o nome
`pd-12m` contradiz o alvo de mês seguinte; a UCI é transversal e não permite OOT verdadeiro. O patch para o RiskCredit
está em [`docs/patches/riskcredit`](docs/patches/riskcredit/README.md), **preparado e não aplicado**: aplicar é decisão
do autor. No serving isolado (`--network none`, raiz somente leitura, 1 CPU, 1 GB), o hash do modelo é conferido antes do
load e um modelo com 1 byte alterado é recusado.

<p align="center">
  <a href="docs/labs/credit_risk/figures/shap_beeswarm.png"><img src="docs/labs/credit_risk/figures/shap_beeswarm.png" width="420"></a>
  <a href="docs/labs/credit_risk/figures/shap_drift_compare.png"><img src="docs/labs/credit_risk/figures/shap_drift_compare.png" width="420"></a><br>
  <sub>SHAP global da família sintética e comparação das atribuições antes e depois do deslocamento de população (E07)</sub>
</p>

---

## 🧱 Azure & Databricks Engineering Lab

Trilha de engenharia de dados com um caso fictício de transações e concessão de crédito, dados sintéticos e seed fixa.

**Prova local (16/16 PASS, escala completa, R$ 0).** Spark 3.5.3 e Delta 3.2.1 reais num contêiner `--network none`;
cada etapa declara o nível de execução.

| Etapa | Nível | Checks |
|---|---|---|
| fontes REST e CDC | processo local | — |
| pipeline ADF S1–S4 no medallion | equivalente semântico + Spark/Delta | 9/9 |
| Gold contra oráculo independente | processo local | paridade exata |
| Databricks Asset Bundle | validação offline de schema | — |
| Databricks Workflow A/B | equivalente semântico + Spark/Delta | 4/4 |
| governança Unity Catalog | cliente mock + Spark/Delta | 8/8 |
| ponte Gold → Credit Risk Lab | processo local | 11/11 |
| filtro SQL com `EXPLAIN` | Spark/Delta | 4/4 |
| pandas, pandas-on-Spark, DataFrame e RDD | Spark/Delta | — |
| benchmark de formatos | Spark/Delta | — |
| Delta time travel, RESTORE e VACUUM | Spark/Delta | — |
| Structured Streaming com watermark e MERGE | Spark/Delta | 5/5 |
| broadcast, skew e AQE | Spark/Delta | — |
| spill com driver de 1 GB | Spark/Delta | — |
| NoSQL por padrão de acesso, dois layouts | equivalente OSS (PostgreSQL) | 4/4 |
| Git disaster recovery, 11 incidentes | processo local | 30/30 |

**Sessão Azure real (09/12/2026, REAL_AZURE, destruída e verificada).** Free Trial com spending limit ligado, região
`eastus`. Um guard recusa operar se o spending limit não estiver ativo.

| Tentativa | Resultado | Achado |
|---|---|---|
| job 1 (D4ds_v5) | FAIL | série v5 indisponível para Free Trial em `eastus` |
| job 2 (D4ds_v4) | FAIL | `DELTA_CONCURRENT_WRITE`: a auto-compactação do runtime confirmou entre a leitura e a escrita |
| job 3 | FAIL | a configuração de sessão não governa tabela managed do Unity Catalog; a propriedade da tabela governa |
| job 4 | **PASS 5/5** | propriedades `delta.autoOptimize.*` desligadas + retry idempotente limitado (1 retry no RESTORE) |
| ADF → job | **PASS 5/5** | atividade `DatabricksJob` com Managed Identity (Contributor só no escopo do workspace), 0 retries |

Números da execução que passou: CDC com 2.000 deletes e evento atrasado descartado; DataFrame igual a SQL em 63.177
linhas; 19.106 clientes acima de R$ 1.000 em 30 dias; DELETE de 63.177 para 15.798 linhas e RESTORE de volta a 63.177
com RTO de 135 s; GRANT para `account users` visível. O pipeline ADF terminou em 559,7 s. O workspace Databricks
trial é recusado em Free Trial, então foi usado o Premium, que habilita o Unity Catalog. A extensão `az datafactory`
descarta o tipo `DatabricksJob`, então o pipeline é publicado por PUT no ARM. Custo estimado ≈ US$ 0,33 pago com
crédito; o lançamento no Cost Management atrasa de 8 a 24 h e será registrado quando aparecer.

O kit [`cloud360/azure_real/`](cloud360/azure_real/) replica a sessão: `preflight → provision → run → export → destroy
--yes → verify`. O export guarda pipeline, linked service, execuções, role assignments, job, runs, metastore, tabelas
com propriedades e grants, e custo, com o ID da assinatura substituído. O destroy também remove o `NetworkWatcherRG`
que a Azure cria sozinha junto com a primeira VNet.

<p align="center">
  <a href="docs/evidence/cloud360/oracle/oracle-showcase-delab-desktop.png"><img src="docs/evidence/cloud360/oracle/oracle-showcase-delab-desktop.png" width="640"></a><br>
  <sub>Seção DE Lab da vitrine pública: as 16 etapas locais, as cinco tentativas na Azure real com a lição de cada uma, as tabelas do Unity Catalog com grants, o ADF, o custo e a destruição verificada</sub>
</p>

---

## 🧠 Verificação / Modelagem

| Camada | O que prova | Resultado |
|---|---|---|
| Testes unitários | contratos, adaptadores, visões, provas, auditorias | `cloud360/tests` 437 OK · `tools/tests` 10 OK |
| Provas por capacidade | execução real local com teardown verificado | 30 provas no `reproof_all`; rodada completa 28/30 e as 2 falhas transitórias PASS sozinhas |
| Oráculos independentes | Gold do Spark contra cálculo independente; Spark/Delta contra referência DuckDB; RiskCredit contra métricas publicadas | paridade exata; hashes Gold preservados; \|Δ\| < 1e-6 |
| Auditoria de integração | cada módulo com código, teste, rota, MCP, evidência | 49 módulos, 0 ligações quebradas, 0 lacunas abertas, 25 justificadas por escrito |
| Auditoria de capacidades e segurança | real × emulado × sintético, artefatos, segredos | PASS_WITH_FINDINGS · 352 artefatos íntegros · 0 segredos · 0 arquivos sensíveis rastreados |
| Matriz de mercado | capacidades contra amostra de 10 vagas (seleção, não censo) | 33/62 com prova local · 52/62 documentadas |
| Catálogo | serviços com nível de prova | 161/232 |
| Vitrine | publicação real verificada | 26/26 · restore fora da VPS 16/16 |

O dashboard nunca calcula números a partir de dado não verificado: se o hash do artefato não bate com o índice, a
visão responde `EVIDENCE_INVALID` ou `EVIDENCE_MISSING`.

**Não verificado nesta revisão:** MCP conectado às contas Azure e Google Cloud (só a AWS foi lida por MCP), fluxo de produção com fila e SLO no
serving de crédito, enforcement real de grants do Unity Catalog fora da sessão Azure, Photon, liquid clustering e
UNDROP, e certificado TLS público na fase AWS (o ALB usou certificado autoassinado).

---

## 🧪 Desenvolvimento Experimental

**Achados reais (não plantados)**, cada um com a correção registrada no
[changelog](docs/progress/CLOUD360_CHANGELOG.md) e no [log de decisões](docs/progress/CLOUD360_DECISION_LOG.md):

- **Colisão de `customer_id` (DE Lab).** A prova completa falhou em `gold_vs_oracle` (5 linhas de inadimplência e 12
  de utilização divergentes). Causa: 7 colisões no gerador de cohort, o efeito aniversário (≈ n²/2N). O gerador
  passou a reatribuir duplicatas, com teste; o run com FAIL ficou no índice ao lado do que passou.
- **Auto-compactação no Unity Catalog.** `DELTA_CONCURRENT_WRITE` em duas tentativas reais; a configuração de sessão
  não basta para tabela managed. Correção por `TBLPROPERTIES` e retry idempotente limitado.
- **Matriz de mercado e hash.** Regenerar a matriz mudou o hash, e a vitrine passou a mostrar `EVIDENCE_INVALID`.
  Uma prova nova (6/6) foi registrada; a recusa do dashboard funcionou como desenhado.
- **RAG só vetorial.** Regrediu com o corpus maior na reauditoria; a indexação passou a usar janelas que o modelo lê
  inteiras (denso 8/9 respondidas, 0 erradas; híbrido 9/9). [Estudo](docs/audit/RAG_RETRIEVAL_STUDY.md).
- **AIOps.** Em 40 cenários sintéticos, o naive venceu o forecast de horizonte curto e só Holt avisou a saturação a
  tempo; os resultados ficaram como saíram. ADWIN: 100 % de detecção e 0 falso alarme, contra Page-Hinkley com 2,1
  falsos alarmes por 1.000.
- **Leituras vazias no Google Drive.** Provas falhavam por espera em metadados do disco sincronizado; laboratórios
  passaram a rodar fora dele, e os blobs fixados são lidos direto do Git.
- **Fase AWS.** `kubectl` rejeitado pelo webhook do EKS emulado, Lambda sem Runtime API no Docker Desktop, zip acima
  de 50 MB, `t3.medium` recusado no Free Plan, KMS sem permissão para o CloudWatch Logs
  ([matriz Floci](docs/floci-compat-matrix.md), [sessão real](docs/AWS_REAL_SESSION.md)).

---

## 🛠️ Tecnologias

**Linguagens:** Python 3.10, HCL, SQL, YAML, JavaScript (UI sem framework) · **IaC e plataforma:** Terraform 1.15
(hashicorp/aws ~> 6), Docker Compose por perfis, k3s, Kustomize, Helm, ArgoCD · **Nuvens:** AWS, Azure, Google Cloud,
OCI; emulador Floci para as quatro · **Dados:** Spark 3.5.3, Delta Lake 3.2.1, DuckDB, PostgreSQL 16, Flyway, Redpanda,
Pub/Sub, Parquet/PyArrow, SQLite · **Orquestração:** Azure Data Factory, Databricks Workflows e Asset Bundles ·
**Governança:** Unity Catalog, Themis (PII/LGPD), auditoria encadeada · **ML:** XGBoost, scikit-learn, SHAP, PSI, ADWIN ·
**Observabilidade:** Prometheus, Alertmanager, Loki, Promtail/Alloy, Grafana, Jaeger, OpenTelemetry (OTLP/HTTP) ·
**Carga e resiliência:** k6, HAProxy, chaos controlado · **Segurança:** Trivy offline, SBOM, varredura de segredos ·
**Agentes:** MCP (stdio, somente leitura), Claude Code · **CI:** GitHub Actions · **Publicação:** Tailscale Funnel na
VPS Oracle Always Free.

---

## 📊 Resultados

### Cloud 360 (local, R$ 0)

| Medida | Valor | Origem |
|---|---|---|
| Testes automatizados | 437 em `cloud360/tests` · 10 em `tools/tests` | `unittest discover` (09/12/2026) |
| Módulos integrados | 49 em 15 camadas, 0 lacunas abertas | `tools/integration_audit.py` |
| Serviços do catálogo com prova | 161/232 (eram 77/232 na baseline da reauditoria) | catálogo v2 + varredura Floci |
| Capacidades com prova local | 33/62 (52/62 documentadas) | `tools/market_matrix.py proof` |
| Observabilidade + AIOps | 18/18, MTTD 30,2 s, MTTR 105,5 s | PR-15 |
| Balanceamento | sem recusas na carga em que uma réplica sozinha recusa 30,7 % | PR-22 |
| Multi-tenant | p95 da vítima do vizinho barulhento 22,7 → 4,6 ms | PR-23 |
| Chaos e restore | RTO ≈ 10 s; RPO 12,3 s (um backup) contra 2,2 s (backup a cada 2 s) | PR-25 |
| FinOps (ratecard hipotético) | right-sizing de US$ 108 para US$ 18/mês; Lambda mais barato só abaixo de 33,6 req/s | PR-26 |
| k3s | rollout quebrado contido, self-healing com 0 requisições falhas, HPA 3 → 6 | PR-29 |
| Imagens | críticas 46 → 7 e altas 1.040 → 434 após atualização autorizada | PR-32 e atualização de 04/12 |
| DBRE | restore de 40.000 linhas com SHA-256 idêntico | PR-14 |
| DE Lab | 16/16 em escala completa | `cloud360.de_proof`, run `ec029137d55d` |
| Credit Risk Lab | 10/14 PASS, 3 PASS_WITH_FINDINGS, 1 PARTIAL | `cloud360.credit_risk_proof` |

Os números de carga, latência e FinOps medem uma máquina local com contenção declarada; não são extrapoláveis para um
cluster nem são preços reais.

### Nuvem real

| Sessão | Resultado | Custo | Estado |
|---|---|---|---|
| AWS, 11/11/2026 | EKS 1.33, 2 nós, apps, Credit Score serverless, e2e 13/13 | US$ 0,86 bruto em créditos, US$ 0,00 faturado | desmontada, 0 recursos em 17 regiões |
| AWS, 12/11/2026 | ArgoCD do GitHub 8/8, ALB HTTPS TLS 1.3, e2e 18/18 | créditos | desmontada |
| AWS + GCP + Azure, 08/12/2026 | a mesma API de score em Lambda (12/12), Cloud Run (15/15) e Functions (13/13), ~25 min no ar | free tier e créditos | destruídas e verificadas |
| Oracle, desde 08/12/2026 | vitrine 26/26, backup externo 4/4, restore fora da VPS 16/16 | Always Free | **no ar** |
| Azure Databricks + ADF, 09/12/2026 | job 5/5, pipeline Succeeded em 559,7 s | ≈ US$ 0,33 estimado em crédito, lançamento pendente | destruída, 0 recursos |

### Fase AWS (v0.4, laboratório local)

| Medida | Valor | Origem |
|---|---|---|
| Recursos por stack (Floci) | 00: 5 · 01: 23 · 02: 27 · 03: 4 · 04: 1 · 05: log group · 06: 19 | saída do `terraform apply` |
| Verificações ponta a ponta | 13/13 | `platform/e2e.py` |
| Treino RiskCredit no cluster | champion XGBoost, ganho de Gini 0,034, 8 artefatos | log do Job |
| Recursos na AWS real (11/11) | 06: 10 (+9 Pod Identity) · 01: 23 · 02: 30 · serverless: 30 | saída do `terraform apply` |
| Custo da sessão 1 por serviço | EKS 0,809 · EC2 0,038 · VPC 0,006 · EBS 0,003 · KMS 0,001 (US$) | Cost Explorer |

---

## 🖼️ Evidências

### Vitrine pública (Oracle, 09/12/2026)

<p align="center">
  <a href="docs/evidence/cloud360/oracle/oracle-showcase-credito-desktop.png"><img src="docs/evidence/cloud360/oracle/oracle-showcase-credito-desktop.png" width="420"></a>
  <a href="docs/evidence/cloud360/oracle/oracle-showcase-plataforma-desktop.png"><img src="docs/evidence/cloud360/oracle/oracle-showcase-plataforma-desktop.png" width="420"></a><br>
  <sub>Seção Crédito (E00–E13, janelas de monitoramento, registry com promoções e rollback) · seção Plataforma com os módulos e o estado de cada um</sub>
</p>
<p align="center">
  <a href="docs/evidence/cloud360/oracle/oracle-showcase-nuvens-desktop.png"><img src="docs/evidence/cloud360/oracle/oracle-showcase-nuvens-desktop.png" width="420"></a>
  <a href="docs/evidence/cloud360/oracle/oracle-showcase-catalogo-desktop.png"><img src="docs/evidence/cloud360/oracle/oracle-showcase-catalogo-desktop.png" width="420"></a><br>
  <sub>Seção Nuvens com o estado de cada conta · catálogo de serviços com nível de prova</sub>
</p>
<p align="center">
  <a href="docs/evidence/cloud360/oracle/oracle-showcase-aiops-desktop.png"><img src="docs/evidence/cloud360/oracle/oracle-showcase-aiops-desktop.png" width="420"></a>
  <a href="docs/evidence/cloud360/clouds/clouds-live-nuvens-desktop.png"><img src="docs/evidence/cloud360/clouds/clouds-live-nuvens-desktop.png" width="420"></a><br>
  <sub>AIOps somente leitura sobre a VPS real · painel em 08/12/2026 com 3 nuvens reais e 3 emuladores no ar ao mesmo tempo</sub>
</p>

### Fase AWS real (`platform/evidence.py --target aws`, 12/11/2026)

<p align="center">
  <a href="docs/evidence/aws/argocd-applications.png"><img src="docs/evidence/aws/argocd-applications.png" width="420"></a>
  <a href="docs/evidence/aws/alb-https-creditscore.png"><img src="docs/evidence/aws/alb-https-creditscore.png" width="420"></a><br>
  <sub>ArgoCD no EKS real: 8 Applications Healthy + Synced puxadas do GitHub (main) · Credit Score servido pelo ALB público com TLS 1.3</sub>
</p>
<p align="center">
  <a href="docs/evidence/aws/aws-inventory.png"><img src="docs/evidence/aws/aws-inventory.png" width="640"></a><br>
  <sub>Inventário lido da conta real: Free Plan ativo, EKS 1.33 ACTIVE, 2 nós, 13 pods, 7 repositórios ECR, Lambda, DynamoDB, budgets e e2e 13/13</sub>
</p>
<p align="center">
  <a href="docs/evidence/aws/grafana-k8s-namespace-ecosystem.png"><img src="docs/evidence/aws/grafana-k8s-namespace-ecosystem.png" width="420"></a>
  <a href="docs/evidence/aws/grafana-node-exporter-full.png"><img src="docs/evidence/aws/grafana-node-exporter-full.png" width="420"></a><br>
  <sub>Grafana OSS no EKS real: pods do namespace <code>ecosystem</code> e Node Exporter Full dos nós EC2</sub>
</p>

ID da conta, IDs IAM e IPs públicos mascarados automaticamente. Outras capturas: `docs/evidence/aws/` e
`docs/evidence/` (fase emulada de 07/11/2026). Os registros completos de cada prova (JSON, logs, exports) ficam no
workspace local; o repositório guarda o índice com os hashes.

---

## 🚀 Aplicações

Laboratório de platform engineering e dados multicloud sem custo; demonstração técnica de portfólio (IaC, Kubernetes,
GitOps, serverless, engenharia de dados, MLOps, risco de crédito, SRE, AIOps, FinOps); ensaio seguro antes de sessões
curtas em nuvem real; referência de como registrar provas com nível de evidência explícito.

---

## 🔭 Visão de Longo Prazo

```text
AWS emulada + real (v0.4) ─► Floci multicloud ─► catálogo e inventário ─► dashboard ─► integrações autorais
                                                                                    ↓
   labs de plataforma (serverless, k3s, LB, chaos, FinOps, BI, RAG, MLOps) ─► observabilidade + AIOps
                                                                                    ↓
   nuvens reais em sessões curtas + vitrine Oracle ─► Credit Risk Lab ─► DE Lab + Azure Databricks real
                                                                                    ↓
            serving de crédito com SLO ─► governança medida no Unity Catalog ─► MCP com escrita aprovada por humano
```

---

## 🗺️ Roadmap

- **F0 — Extração do curso e AWS emulada** ✅ Concluída — `tools/course_kb`, matriz de compatibilidade Floci.
- **F1 — Stacks de alvo duplo, EKS, GitOps, serverless** ✅ Concluída — 7 stacks no Floci, e2e 13/13.
- **F2 — Sessões AWS reais** ✅ Concluída — 11 e 12/11/2026, e2e 18/18, desmontadas.
- **PR-00/01 — Auditoria da baseline e workspace de referências** ✅ Concluída — `73ce170`, `30824c6`.
- **PR-02 a PR-05 — Floci multicloud, catálogo, inventário e dashboard** ✅ Concluída — S3, Blob, GCS, Pub/Sub, 3 provedores.
- **PR-06 a PR-14 — Integrações autorais e dados** ✅ Concluída — RetentIQ → Argus, Gold, manifesto RiskCredit, Themis, MCP local, Customer360, CDC, PostgreSQL, Spark/Delta.
- **PR-15 a PR-18 — Plataforma, observabilidade, traces, IaC PostgreSQL, stream** ✅ Concluída — 18/18, 20/20, 14/14, 18/18.
- **PR-19 a PR-34 — Labs de plataforma** ✅ Concluída — serverless, OCI, MLOps, LB, multi-tenant, RAG, chaos, FinOps, BI, mercado, k3s, CI, SQS/DynamoDB, Trivy, topologia, ADWIN.
- **Nuvens reais e vitrine Oracle** ✅ Concluída — 08/12/2026, 3 nuvens destruídas, vitrine 26/26 no ar.
- **Reauditoria** ✅ Concluída — PASS_WITH_FINDINGS, 30/30 com as reexecuções isoladas.
- **Credit Risk Lifecycle Lab** ✅ Concluída — E00–E13, resolução P0.
- **Azure & Databricks Engineering Lab** ✅ Concluída — 16/16 local, Azure real 5/5, destruída.
- **MCP com as contas reais** ✅ Concluída — perfil somente leitura testado na AWS real (12/11/2026); sessões reais encerradas, sem recurso para ler.
- **Limpeza do Google Cloud** ✅ Concluída — 09/12/2026, inventário só de leitura e projeto do laboratório excluído.
- **v0.6 — Evolução técnica** ⏳ Planejada — ver Próximos Passos.

---

## 🕓 Histórico e Mudanças

| Versão | Data | O que mudou |
|---|---|---|
| v0.1.0 | 2026-11-06 | Master criado: plataforma (movida do Enterprise), perfis `free`/`real`, manifesto dos repositórios, contratos, MCP, e2e 13/13 |
| v0.2.0 | 2026-11-07 | Stack `06-identity` (deployer com MFA, MCP somente leitura, `free-plan-guard`, budgets, Pod Identity por app), `tools/offload.py`, evidências visuais, runbook da AWS real |
| v0.3.0 | 2026-11-11 | Execução na AWS real (Free Plan): state local, overlays `aws` com Pod Identity, e2e 13/13, evidências mascaradas, offload e desmonte |
| v0.3.1 | 2026-11-12 | Repositório publicado; MCP real testado na conta; relato completo da sessão real com custo medido (US$ 0,86) e varredura das 17 regiões |
| v0.3.2 | 2026-11-12 | CI verde no GitHub (up/kubectl/down no Floci); guia de estudo do código fora da AWS |
| v0.4.0 | 2026-11-12 | Sessão real 2: ArgoCD puxando do GitHub e ALB + HTTPS; e2e 18/18; diagrama de arquitetura; inventário e snapshot do que existiu na nuvem |
| v0.5.0 | 2026-12-09 | **Master Cloud 360:** auditoria F0, Floci AWS/Azure/GCP/OCI, catálogo v2 (161/232), dashboard e API, integrações autorais, MCP local, observabilidade e AIOps, 16 labs de plataforma, nuvens reais em sessões curtas, vitrine Oracle permanente, reauditoria, Credit Risk Lifecycle Lab, Azure & Databricks Engineering Lab com sessão real; repositório renomeado para `Master-Cloud-360` |

Detalhes por etapa: [changelog](docs/progress/CLOUD360_CHANGELOG.md) ·
[histórico de execução](docs/progress/CLOUD360_HISTORICO_EXECUCAO.md) ·
[arquivo mestre](docs/progress/CLOUD360_MASTER.md) · [decisões](docs/progress/CLOUD360_DECISION_LOG.md) ·
[README da v0.4.0 arquivado](docs/archive/README_v0.4.0.md).

---

## 🔮 Próximos Passos

**Concluído nesta versão:** Cloud 360 local completo, quatro nuvens reais validadas e destruídas, vitrine pública,
laboratórios de crédito e de engenharia de dados, auditorias PASS_WITH_FINDINGS e, em 09/12/2026, a limpeza do Google
Cloud: inventário só de leitura (nenhum serviço, repositório, bucket ou tópico residual) e exclusão do projeto do
laboratório, com faturamento desligado e janela de restauração de cerca de 30 dias.

**MCP — situação e próximos passos.** O servidor MCP local somente leitura, os contratos por provedor e o checklist de
autorização estão prontos, e o perfil real foi testado na conta AWS em 12/11/2026: AWS MCP Server com 8 ferramentas e
`eks-mcp-server` com 16, lendo STS, EKS e S3 por uma role `ReadOnlyAccess` com MFA e credenciais de 1 hora. Depois disso,
as sessões reais de AWS, Google Cloud e Azure foram usadas e destruídas com verificação; na nuvem ficaram só a vitrine
Oracle e o backup externo dela. Não há, portanto, conta com recurso ativo para o MCP ler. Os próximos passos são:
1. reconectar o perfil somente leitura apenas quando uma sessão real for reaberta, um provedor por vez, seguindo os
   [contratos MCP](docs/audit/MCP_CONNECTION_CONTRACTS.md);
2. levar o mesmo contrato de leitura a Azure e Google Cloud, que hoje são lidos por SDK e CLI, não por MCP;
3. na v0.6, um perfil de escrita com aprovação humana por operação (abaixo).

**Decisões do autor (Yuri):**
- aplicar ou não o [patch P0 do RiskCredit](docs/patches/riskcredit/README.md), hoje preparado e validado numa cópia do pin;
- escolher a conversão de horizonte da PD (PD de 12 meses por hazard constante ou taxas mensais);
- endurecimento do Coolify na VPS: fica com o autor, para depois. Até lá, a proteção das portas administrativas é
  **indireta**: a Security List da OCI as bloqueia como controle compensatório, e a vitrine roda isolada, sem depender do
  Coolify ([proposta](docs/runbooks/cloud360/COOLIFY_HARDENING_PROPOSAL.md)).

**Depende de terceiros:** registrar o custo da sessão Azure quando o Cost Management lançar o valor.

**Pendência de CI:** o workflow `platform-floci` voltou a falhar no GitHub em 09/12/2026 com `409 Cluster already exists`
no `CreateCluster` do EKS emulado. A imagem do floci (mesmo digest) e o provider AWS (v6.72.0) são os mesmos do run verde
de 12/11/2026. O floci conclui a criação, mas o provider repete a chamada. Baixar a imagem do k3s antes não resolveu.
Próximo passo: um disparo manual com `tf_log=DEBUG` (entrada já existente no workflow) para ver a resposta que provoca a
repetição. O `cloud360-ci` segue verde.

**Evolução técnica planejada (v0.6):**
- **Serving de crédito em padrão de produção:** inferência com fila, controle de concorrência, backpressure e SLOs de
  latência e disponibilidade acompanhados por error budget.
- **Governança de dados no Unity Catalog:** enforcement de permissões medido com mais de um principal (usuários, grupos
  e service principals), com a negação registrada como evidência, e não só a concessão.
- **Inteligência de mercado em escala:** ampliar a matriz de vagas da amostra atual de 10 para as 18 famílias de função
  previstas no plano, com coleta reprodutível e versionada.
- **Observabilidade distribuída na vitrine:** tracing ponta a ponta, do navegador à API e à leitura das evidências,
  correlacionado com métricas e logs.
- **Agentes com escrita governada:** perfil MCP de escrita com aprovação humana por operação (human-in-the-loop),
  menor privilégio e trilha de auditoria de cada ação.

---

## ▶️ Como rodar localmente

Pré-requisitos: Python 3.10, Docker Desktop (VM com ≥ 4 CPU e 12 GB para os labs pesados), Terraform ≥ 1.10.
As dependências Python de teste estão em `cloud360/requirements-ci.txt`.

```bash
git clone --recurse-submodules https://github.com/Yuri-Fernando/Master-Cloud-360.git
cd Master-Cloud-360
python -m pip install -r cloud360/requirements-ci.txt

# Suíte e gates offline (o mesmo ponto de entrada do GitHub Actions)
python -B -m tools.ci                      # numa cópia limpa do commit
python -B -m unittest discover -s cloud360/tests -p "test_*.py"

# Painel e API locais (leem só evidência conferida)
python -B -m cloud360.dashboard            # http://127.0.0.1:8765

# Provas (exemplos)
python -B -m cloud360.credit_risk_proof    # Credit Risk Lab E00–E13, rede bloqueada (≈ 4 min)
python -B -m cloud360.de_proof --quick     # DE Lab em escala pequena (≈ 20 min, exige a imagem cloud360-de-lab:3.5)
python -B -m tools.reproof_all             # reexecuta todas as provas locais

# Auditorias
python -B tools/integration_audit.py
python -B tools/capability_audit.py
python -B -m tools.market_matrix check

# Fase AWS (Floci): ver platform/README.md
python platform/lab.py floci-up && python platform/lab.py up && python platform/e2e.py
python platform/lab.py down && python platform/lab.py floci-down
```

| Ambiente | Situação |
|---|---|
| Windows 11 + Docker Desktop (WSL2), Python 3.10 | verificado nesta revisão (suíte completa, auditorias, provas do DE Lab e do Credit Risk Lab) |
| GitHub Actions (ubuntu-24.04) | `cloud360-ci` verde; `platform-floci` em falha desde 09/12/2026 (ver Limitações) |
| Nuvem real | só com autorização explícita; kits em `cloud360/*_deploy_proof.py` e `cloud360/azure_real/` |

Notebooks executados: [`notebooks/credit_risk/`](notebooks/credit_risk/) e [`notebooks/de_lab/`](notebooks/de_lab/).

---

## 📁 Estrutura do repositório

```text
Master-Cloud-360/
├── cloud360/            # núcleo do Cloud 360: provas (*_proof.py), adaptadores, plataforma, dashboard, MCP
│   ├── aiops/           # detecção, previsão, RCA, remediação governada, avaliação, VPS watch
│   ├── azure_real/      # kit da sessão Azure real (ADF, job Databricks, notebook UC, lab e registro)
│   ├── credit_risk/     # métricas, RiskCredit nos pins, SHAP, sintético, monitoramento, governança, serving
│   ├── data_engineering/# medallion, REST/CDC, streaming, formatos, performance, ADF/Workflows locais, UC, NoSQL, Git DR
│   ├── iac/             # Terraform: PostgreSQL/RDS fail-closed, serverless AWS (módulo, alvo Floci e AWS)
│   ├── labs/            # Compose e configs: observabilidade, DBRE, chaos, FinOps, k8s, LB, carga, RAG, Spark
│   ├── serverless/      # núcleo de scoring e adaptadores Lambda, Cloud Run e Azure Functions
│   ├── web/             # UI do Multicloud Command Center
│   ├── tests/           # 437 testes
│   └── platform_modules.json  # registro dos 49 módulos
├── tools/               # CI, auditorias, matriz de mercado, reproof, vitrine Oracle, pins, contexto, MCP, offload
├── contracts/           # JSON Schemas entre repositórios
├── deploy/oracle/       # Compose, deploy.sh e configuração da vitrine (sem segredos)
├── platform/            # fase AWS: lab.py, e2e.py, Terraform 00–06, imagens, k8s, serverless
├── gitops/              # Kustomize base/overlays e ApplicationSet
├── ecosystem/           # repos.json — manifesto e pins dos repositórios do ecossistema
├── envs/ · mcp/         # perfis free/real e perfis MCP
├── notebooks/           # notebooks executados do Credit Risk Lab e do DE Lab
├── repos/               # enterprise-automation (submodule: módulos Terraform)
└── docs/                # progresso, auditorias, runbooks, laboratórios, evidências, mercado, arquivo
```

**Não versionado, de propósito:** `_private/` (artefatos completos das provas, exports e backups das sessões reais,
configuração da VPS), estado e credenciais de laboratório (`platform/.state`, `platform/.kube`, `envs/real/*.auto.tfvars`,
`.env`, `.mcp.json`) e `docs/private/`, que reúne localmente as instruções e o planejamento de trabalho com IA, o
material de entrada (especificações, adendos, catálogo de vagas), auditorias de trabalho e o material de estudo pessoal.
O [`.gitignore`](.gitignore) lista cada regra.

---

## 📚 Documentação

| Documento | Conteúdo |
|---|---|
| [`docs/README.md`](docs/README.md) | índice geral: o que fazer → qual runbook ou documento |
| [`docs/progress/CLOUD360_MASTER.md`](docs/progress/CLOUD360_MASTER.md) | marcos com datas, evidência e próximo passo |
| [`docs/progress/CLOUD360_STATUS.md`](docs/progress/CLOUD360_STATUS.md) | estado de cada entrega, PR a PR |
| [`docs/progress/CLOUD360_HISTORICO_EXECUCAO.md`](docs/progress/CLOUD360_HISTORICO_EXECUCAO.md) | o que foi implementado e testado, com commits |
| [`docs/progress/CLOUD360_CHANGELOG.md`](docs/progress/CLOUD360_CHANGELOG.md) · [`CLOUD360_DECISION_LOG.md`](docs/progress/CLOUD360_DECISION_LOG.md) | mudanças e decisões com motivo |
| [`docs/CLOUD360_VISAO_TECNICA.md`](docs/CLOUD360_VISAO_TECNICA.md) | visão técnica consolidada |
| [`docs/audit/`](docs/audit/) | baseline, capacidades, integração, cadeia de suprimentos, reauditoria, prontidão e contratos MCP, matriz Floci |
| [`docs/labs/credit_risk/`](docs/labs/credit_risk/README.md) | Credit Risk Lifecycle Lab: arquitetura, contratos, mapa de código, resultados, resolução P0, roteiro de demo |
| [`docs/labs/de_lab/`](docs/labs/de_lab/README.md) | DE Lab: relatório, resultados, plano, sessão, runbook e resultados da Azure real |
| [`docs/runbooks/cloud360/`](docs/runbooks/cloud360/) | runbooks por etapa (Floci, catálogo, dashboard, dados, MCP, observabilidade, SRE, vitrine) |
| [`docs/market/`](docs/market/CLOUD360_MARKET_MATRIX.md) | matriz de mercado e vagas |
| [`docs/evidence/cloud360/index.json`](docs/evidence/cloud360/index.json) | índice de evidências com SHA-256 de cada execução |
| [`docs/AWS_REAL_SESSION.md`](docs/AWS_REAL_SESSION.md) · [`docs/aws-real/INVENTARIO.md`](docs/aws-real/INVENTARIO.md) | fase AWS: sessões reais e inventário |
| [`docs/GUIA_DE_ESTUDO.md`](docs/GUIA_DE_ESTUDO.md) | código da fase AWS explicado |
| [`platform/README.md`](platform/README.md) · [`mcp/README.md`](mcp/README.md) · [`docs/IAM_ROLES.md`](docs/IAM_ROLES.md) | laboratório AWS, MCP e roles |

---

## ⚠️ Limitações

- **Emulador não é nuvem.** Resultados no Floci provam SDK, contrato e teardown, não roteamento real, limites de
  serviço, IAM completo nem desempenho gerenciado. O catálogo marca cada serviço com o nível de prova.
- **Equivalentes declarados.** O runner ADF local e o executor de Workflows cobrem um subconjunto; o Unity Catalog local
  é mock; o PostgreSQL não reproduz RU nem particionamento do Cosmos DB. Só a sessão Azure real comprova o serviço
  gerenciado, e apenas no que foi exercitado.
- **Medições locais.** Latência, throughput e capacidade medem uma máquina com contenção declarada. Os custos de
  FinOps usam ratecard hipotético.
- **Dados.** Tudo é sintético ou público (UCI). A UCI é transversal: não há OOT verdadeiro nos dados públicos.
- **Crédito.** O RiskCredit segue `PendingManualApproval`; E12 continua PARTIAL (sem fila nem SLO); fairness usa grupo
  sintético e é só triagem.
- **MCP real.** Testado só na AWS, em modo somente leitura; Azure e Google Cloud não foram lidos por MCP. Não existe
  perfil de escrita.
- **VPS.** As portas administrativas do Coolify dependem de proteção indireta (Security List da OCI); o endurecimento
  fica com o autor.
- **Evidência completa local.** O índice público guarda hashes; os artefatos completos ficam fora do Git, então a
  conferência dos hashes exige o workspace do autor.
- **Custo da Azure.** O valor de 09/12/2026 é estimativa até o lançamento no Cost Management.
- **CI `platform-floci`:** em falha no GitHub desde 09/12/2026 (409 no `CreateCluster` do EKS emulado), pendência
  descrita em Próximos Passos.
- **Fase AWS:** Prometheus recebe 401 do kubelet no EKS emulado; ALB com certificado autoassinado; o submodule
  `repos/enterprise-automation` aponta para commit não enviado ao GitHub.

---

## Status

🟡 Em desenvolvimento — Cloud 360 consolidado localmente (49 módulos, 437 + 10 testes, auditorias PASS_WITH_FINDINGS),
validado em AWS, Azure (incluindo Databricks e Data Factory), Google Cloud e OCI em sessões curtas destruídas com
verificação, MCP testado na AWS real e vitrine pública permanente na Oracle. Pendente: decisões do autor (Yuri).

---

## Contexto / Observações

Peça de portfólio pessoal, não afiliada à AWS, Microsoft, Databricks, Google, Oracle, HashiCorp, Floci ou a qualquer
curso. Material de curso não é redistribuído: os padrões foram reescritos como código próprio. Nenhum dado de cliente
real é usado; os laboratórios usam dados sintéticos e públicos. As métricas são de laboratório, com origem indicada;
estimativas de custo são marcadas como estimativas. Os produtos integrados vivem nos próprios repositórios e são
lidos por pins, sem alteração do upstream.

---

## 🔗 Projetos Relacionados

| Projeto | Relação |
|---|---|
| [Enterprise Cloud Automation Platform](https://github.com/Yuri-Fernando/enterprise-cloud-automation-platform) | biblioteca de módulos Terraform (submodule) |
| [Argus](https://github.com/Yuri-Fernando/Argus) | destino dos eventos (Bronze/Silver/Gold) e produto implantado no EKS |
| [RetentIQ](https://github.com/Yuri-Fernando/retentiq) | produtor de eventos de cliente (`customer_activity.v1`) |
| [ThemisAI](https://github.com/Yuri-Fernando/themis-ai) | governança e gate de PII/LGPD |
| [OmniMind AI OS](https://github.com/Yuri-Fernando/OmniMind_AI_OS) | agente e RAG |
| [Churn Intelligence](https://github.com/Yuri-Fernando/Churn_intelligence) | serving de churn |
| [RiskCredit](https://github.com/Yuri-Fernando/RiskCredit) | treino e champion de risco de crédito avaliado offline |
| [Credit Score Predictor AWS](https://github.com/Yuri-Fernando/Credit-Score-Predictor---AWS-Streamlit) | serving serverless do score |
| [Projetos_Pessoais](https://github.com/Yuri-Fernando/Projetos_Pessoais) | hub de submodules |

---

## 🤖 Autor

**Yuri Fernando Dubbern**

Engenharia Elétrica · Ciência da Computação · Inteligência Artificial ·
Sistemas Embarcados · Projeto de Hardware · Pesquisa e Desenvolvimento

[LinkedIn](https://www.linkedin.com/in/yuridubbern) · [GitHub](https://github.com/Yuri-Fernando) · [Lattes](http://lattes.cnpq.br/7151392692642166) · [Linktree](https://linktr.ee/yuri.f.dubbern)

---

## Licença

MIT — ver [LICENSE](LICENSE).
