# Master Cloud 360 · Visão técnica definitiva

Este documento descreve o que está implementado no repositório em 08/12/2026, na branch
`feat/cloud360-pr15-platform-core`. Cada afirmação aponta para código, teste, prova com artefato verificado por
SHA-256 ou registro histórico. O que é só intenção aparece como pendente, e os números vêm dos relatórios gerados
listados no fim. Para conferir um número, rode o comando do relatório correspondente.

## 1. Origem e evolução

| Fase | O que foi | Onde está a prova |
|---|---|---|
| Projeto de risco de crédito | Modelo de credit score (treino RiskCredit, servido como Credit Score) em Lambda, DynamoDB e API Gateway na AWS | `platform/images/riskcredit-train`, `platform/images/creditscore-app`, stack R4 em `docs/aws-real/INVENTARIO.md` |
| AWS-Project v0.4.0 | Plataforma AWS em Terraform (sete stacks: backend, rede, EKS, workloads, monitoramento, identidade), GitOps com Kustomize e Argo CD, CI em Floci | `platform/terraform/00-backend` … `06-identity`, `gitops/`, `.github/workflows/platform-floci.yml`, baseline `f26489b` |
| Sessões reais na AWS (11 e 12/11/2026) | EKS, ALB, ACM, Lambda e DynamoDB criados, validados (13/13 e 18/18) e destruídos | `docs/AWS_REAL_SESSION.md`, `docs/aws-real/` (inventário mascarado a partir dos states Terraform) |
| Cloud 360 (F0 a PR-34 e reauditorias) | Ampliação para quatro provedores com emuladores Floci, laboratório local de dados, ML, observabilidade, AIOps, SRE e FinOps, painel único e vitrine pública | `docs/progress/CLOUD360_MASTER.md`, `CLOUD360_HISTORICO_EXECUCAO.md`, índice `docs/evidence/cloud360/index.json` |

O fio condutor é o mesmo caso de negócio. O modelo de crédito vira um contrato de manifesto (PR-09). O núcleo de
scoring roda igual em Lambda, Cloud Run e Azure Functions (PR-19). Os dados de clientes da RetentIQ passam pelo
pipeline Argus até a Customer360 (PR-06 a PR-18). Observabilidade, AIOps e FinOps operam sobre esses workloads.

## 2. Regras que moldam a arquitetura

- O orçamento em nuvem real é R$ 0. Toda sessão real exige autorização explícita, roda sob flag e termina
  desligada. A exceção é a vitrine Oracle Always Free.
- Emulado não é nativo. Um equivalente open source local é registrado como `PATTERN_OSS_LOCAL`, nunca como serviço
  do provedor provado.
- Só conta como prova uma execução PASS registrada no índice cujo artefato confira pelo SHA-256. O resto fica
  `NOT_VERIFIED`.
- Contêineres de laboratório ficam em loopback, com projeto Compose próprio (`cloud360-lab`). O Floci AWS não recebe
  o socket do Docker; só o perfil `floci-aws-lambda` o recebe.
- Falhas ficam no índice ao lado da correção (`failed_then_fixed`), e nenhum teste é afrouxado para passar.

## 3. Arquitetura

```mermaid
flowchart LR
  subgraph Fontes
    REG[platform_modules.json<br/>47 módulos]
    IDX[(index.json<br/>evidências + SHA-256)]
    CAT[catálogo v2<br/>232 serviços]
  end
  subgraph Laboratório local
    FLOCI[Floci AWS · Azure · GCP · OCI]
    DATA[Redpanda · Spark/Delta · DuckDB · PostgreSQL]
    OBS[Prometheus · Alertmanager · Loki · Promtail · Jaeger · Grafana]
    RUN[k3s · HAProxy · k6 · chaos]
  end
  PROOFS[provas *_proof.py<br/>tools.reproof_all]
  API[dashboard.py<br/>API /api/v1/*]
  MCP[mcp_readonly<br/>6 ferramentas só leitura]
  UI[Command Center web]
  SHOW[Vitrine Oracle<br/>snapshot revisado]
  PROOFS --> FLOCI & DATA & OBS & RUN
  PROOFS -->|artefato + hash| IDX
  REG & IDX & CAT --> API --> UI
  API --> MCP
  API -->|export sem segredo| SHOW
```

Os componentes se organizam em 19 camadas no registro (`cloud360/platform_modules.json`). Tabela gerada do
registro nesta data:

| Camada | Módulos (estado) |
|---|---|
| Catálogo de capacidades | catalog, market_matrix (testados localmente) |
| Sandbox | sandbox (API de emulador), chaos_lab, lab_runtime |
| Adaptadores de provedor | storage, pubsub, queue OCI, dados AWS, varredura multicloud (API de emulador); live_clouds (E2E validado) |
| Inventário | inventory (emulador); aws_real_records (histórico real) |
| Infraestrutura como código | iac_postgres (Terraform contra emulador), ci_pipeline |
| Workloads | workload, loadgen; serverless_lab, load_balancer_lab, k8s_lab, multi_tenant_lab (runtime local) |
| Integração de dados | customer_activity, customer360, activity_stream, incremental_sql, postgres_dbre |
| Modelos | model_manifest, mlops_registry, governed_rag |
| Observabilidade | telemetry, tracing, observability_stack |
| FinOps | finops_lab, storage_manager |
| Segurança e política | governance_gate (Themis), image_scan (com SBOM e runtime) |
| AIOps | aiops, aiops_drift |
| Painel | dashboard, bi_lab; oracle_showcase (E2E validado, real ativo) |
| MCP | mcp_readonly; mcp_real_profiles (conexão real pendente) |
| Jarvis | platform_registry, context_ingest, jarvis_workspace; ecosystem_repos (documentado) |

Classificação exibida no painel: 18 simulados, 14 sob demanda, 8 emulados, 3 reais ativos, 2 desligados após
validação e 2 evidências históricas.

## 4. Provedores, serviços e emuladores

O catálogo v2 é canônico (232 serviços, 58 por provedor, SHA-256 `e253511a…`). O nível de prova de cada serviço:

| Nível | Serviços |
|---|---|
| Real ativo | 1 (vitrine OCI) |
| Real validado e desligado | 8 |
| Plano de dados provado no emulador | 43 |
| Plano de controle provado no emulador | 56 |
| Padrão provado com equivalente open source local | 53 |
| Sem prova | 71 |

| Provedor | Com prova | Total |
|---|---|---|
| AWS | 51 | 58 |
| Azure | 38 | 58 |
| GCP | 36 | 58 |
| OCI | 36 | 58 |

Emuladores: Floci 2.4.0 (AWS), floci-az 0.17.0, floci-gcp 0.13.0 e floci-oci 0.8.0, sempre por pin. Os limites
do emulador ficam como `UNSUPPORTED` com motivo. Exemplos: o ECR exige o socket do Docker, e o SQL do Athena exige
o contêiner DuckDB. Os 71 serviços sem prova estão justificados um a um em
[SERVICE_COVERAGE](audit/SERVICE_COVERAGE.md), e o mapa por operação está em
[FLOCI_SERVICE_MATRIX](audit/FLOCI_SERVICE_MATRIX.md).

## 5. Fluxos de dados

```mermaid
flowchart LR
  RQ[RetentIQ<br/>eventos de compra] --> PS[Pub/Sub Floci GCP<br/>ou Redpanda]
  PS --> BR[Argus Bronze<br/>Parquet]
  BR --> SV[Silver] --> GD[Gold]
  GD --> SD[Spark/Delta<br/>incremental + reconciliação]
  SD --> C360[Customer360<br/>SQL + insights]
  GD --> BI[schema bi no PostgreSQL<br/>Grafana]
  RC[RiskCredit treino] --> MF[manifesto] --> CS[Credit Score<br/>Lambda · Cloud Run · Functions]
  MF --> REGM[registro MLOps<br/>gate · promoção · rollback · drift]
```

- O contrato `customer_activity.v1` tem schema com amostras válida e inválida (`contracts/`).
- O CDC incremental roda em DuckDB (PR-13). Migrações Flyway, backup e restore do PostgreSQL estão no PR-14 e no
  PR-17.
- O stream integrado Redpanda → Argus → Spark/Delta → Customer360 está no PR-18.

## 6. Fluxos de execução

1. `tools.lab up <perfil>` prepara as configurações fora do Drive e confere portas. Desde 08/12/2026, ele também
   toma o lock exclusivo do projeto: duas provas não sobem ao mesmo tempo.
2. Cada `*_proof.py` sobe só o que precisa, executa as checagens, grava o artefato em `_private/` e imprime o
   SHA-256. Depois derruba o que subiu.
3. O artefato e o hash entram no índice, e o painel e o MCP leem só artefatos que conferem.
4. `tools.reproof_all` reexecuta tudo em série. `tools.capability_audit` cruza registro, índice, artefatos,
   segurança e reexecução e produz o veredito.

## 7. Domínios

| Domínio | Implementado e provado | Classificação |
|---|---|---|
| Serverless | O mesmo núcleo de scoring em Lambda (Floci), Cloud Run e Azure Functions locais. Kits de deploy real usados uma vez e desligados (AWS, GCP, Azure) | runtime local; real validado e desligado |
| Kubernetes | k3s descartável em Docker, imagem importada por digest, Pod Security restricted, rolling update e rollback (PR-29) | runtime local |
| Data Engineering | Medalhão Bronze/Silver/Gold, Spark/Delta, CDC, Flyway, IaC PostgreSQL fail-closed | simulado (dados sintéticos) |
| MLOps | Registro com gate de métrica, promoção, rollback e alerta de drift (ADWIN e Page-Hinkley, PR-34) | simulado |
| LLMOps / RAG | RAG governado sem LLM: índice por tenant, citação por frase, quarentena de injeção, PII redigido (Themis fixado), auditoria encadeada; backends BM25, OmniMind vetorial e híbrido | simulado |
| AIOps | Detecção (EWMA, MAD, estática), previsão de saturação, RCA por grafo de dependências, remediação com política e trilha auditada; leitura e recomendação sobre a VPS real | simulado + real só leitura |
| SRE | Runbooks, SLOs, alertas de latência e saturação, MTTD/MTTR medidos, chaos com raio de impacto verificado e rollback | simulado |
| Testes de carga | k6 com perfil de capacidade (PR-15), balanceamento HAProxy com failover | runtime local |
| Multi-tenancy | Quotas por plano no balanceador, isolamento no RAG e no MCP | runtime local |
| FinOps | Custo hipotético por cenário (cobrado: 0), recursos residuais, gerenciador de armazenamento | estimado |
| Segurança | Varredura de segredos (arquivos e histórico), Trivy offline nas imagens, SBOM e licenças, endurecimento por serviço, guardas de exportação da vitrine | testado localmente |
| Observabilidade | Prometheus, Alertmanager, Loki, Promtail, Jaeger e Grafana; traces OTLP; log → trace | testado localmente |
| Self-healing | Remediação aprovada por política em alvo de sandbox; fora do sandbox ou com shell: `blocked_by_policy` | simulado |

## 8. Resultados experimentais

- **AIOps** (`docs/audit/AIOPS_STUDY.md`, run `cloud360-aiops-study-06605d9bbf1a`, PASS_WITH_FINDINGS):
  - Em saturação, a regra estática no limite tem F1 de 0,998.
  - A regra da VPS com piso de efeito passou de F1 0,840 para 0,911.
  - Em 22 tipos de incidente:

    | Método | Detecção | RCA top-1 | Execuções com declaração falsa |
    |---|---|---|---|
    | Regra da VPS | 100 % | 92,4 % | 41,9 % |
    | Base estática | 98,1 % | 99 % | 1,9 % |

  - No simulado real, o atraso até o alerta é 100 % explicado pelo `for: 5m` da regra.
- **RAG** (`docs/audit/RAG_RETRIEVAL_STUDY.md`):
  - A regressão do backend só vetorial tinha uma causa medida: o modelo lê 128 tokens, e 112 de 158 trechos passam
    disso.
  - A indexação em janelas levou os itens conhecidos de 48 % para 77 % e o portão a 8/9 respostas sem nenhuma
    errada.
  - O híbrido ficou em 100 %.
- **Restore** (`tools.oracle_restore`): a vitrine foi reconstruída só a partir do backup externo, fora da VPS (16/16).
- **Cadeia de suprimentos** (`docs/audit/SUPPLY_CHAIN.md`): há SBOM das imagens fixadas. O endurecimento completo
  vale para poucos serviços do laboratório, e cada lacuna está listada como recomendação.

## 9. Evidências históricas e infraestrutura real

| Ambiente | Estado | Evidência |
|---|---|---|
| AWS | Desligado após validação (11 e 12/11/2026) | `docs/AWS_REAL_SESSION.md`, inventário mascarado |
| Azure e GCP | Kits reais executados uma vez e desligados | `docs/runbooks/cloud360/CLOUD_DEPLOY_KITS.md` |
| Oracle OCI | Vitrine pública ativa: snapshot só leitura, HTTPS pelo Tailscale Funnel, portas administrativas fechadas por fora | `oracle_showcase_2026_12_08` |

A vitrine é uma demonstração somente leitura, não um ambiente comercial de produção. O projeto GCP residual tem
procedimento de limpeza ([GCP_LAB_CLEANUP](runbooks/cloud360/GCP_LAB_CLEANUP.md)) que aguarda autorização.

## 10. Limitações

- Os dados do laboratório são sintéticos. Nenhum número descreve produção, cliente ou escala real.
- Os emuladores cobrem parte das APIs. Serviços gerenciados pagos sem equivalente gratuito ficam sem prova.
- O AIOps foi avaliado em séries sintéticas com rótulo. Sobre a VPS real, ele só lê e recomenda.
- O RAG não usa LLM: as respostas são extrativas. O backend só vetorial ainda erra 2 de 15 perguntas independentes.
- O Coolify da VPS publica portas administrativas em `0.0.0.0`, protegidas só pela Security List. Há proposta de
  endurecimento, não aplicada ([COOLIFY_HARDENING_PROPOSAL](runbooks/cloud360/COOLIFY_HARDENING_PROPOSAL.md)).
- A integração com o workspace privado do Jarvis está pendente (`PENDING_PRIVATE_JARVIS_INTEGRATION`).

## 11. Requisitos e reprodutibilidade

- Requisitos: Windows ou Linux com Docker local, Python 3.10, Terraform 1.15, kubectl e Chrome (capturas do painel).
  Os limites de memória somados por perfil (`tools/lab.py plan`) vão de 112 MiB (chaos) a 2.304 MiB (observability)
  e 3.072 MiB (k8s); as provas sobem um perfil por vez. Imagens e caches ficam fora do repositório.
- Reprodução: `py -3.10 -B -m unittest discover -s cloud360/tests -p "test_*.py"`, depois
  `py -3.10 -B -m tools.reproof_all` (série, com lock) e
  `py -3.10 -B -m tools.capability_audit --markdown docs/audit/CAPABILITY_AUDIT.md`.
- A CI limpa (`tools/ci.py`) roda a suíte, as referências, a matriz e a auditoria numa cópia do commit sem `_private`.

## 12. Vocabulário de estado

| Termo | Significado aqui |
|---|---|
| Implementado | Código no repositório e registrado num módulo |
| Integrado | A auditoria de integração não acha ligação quebrada; lacunas abertas ou justificadas estão listadas |
| Executável | Tem comando de execução documentado |
| Testado | Coberto pela suíte unitária |
| Validado | Prova PASS com artefato que confere pelo SHA-256 |
| Emulado | Validado contra Floci ou outro emulador |
| Documentado | Só runbook ou registro (ex.: `ecosystem_repos`) |
| Ativo em infraestrutura real | Só a vitrine Oracle |
| Desligado após validação | AWS, Azure e GCP |
| Pendente / bloqueado | Depende de autorização ou credencial (ex.: `mcp_real_profiles`, limpeza GCP, Coolify) |
| Não suportado | Limite do emulador registrado com motivo |

## 13. Onde conferir

| Relatório | Comando |
|---|---|
| [CAPABILITY_AUDIT](audit/CAPABILITY_AUDIT.md) | `py -3.10 -B -m tools.capability_audit --markdown docs/audit/CAPABILITY_AUDIT.md` |
| [INTEGRATION_AUDIT](audit/INTEGRATION_AUDIT.md) | `py -3.10 -B -m tools.integration_audit --markdown docs/audit/INTEGRATION_AUDIT.md` |
| [SERVICE_COVERAGE](audit/SERVICE_COVERAGE.md) | gerado pela varredura multicloud |
| [AIOPS_STUDY](audit/AIOPS_STUDY.md) | `py -3.10 -B -m cloud360.aiops.study --markdown docs/audit/AIOPS_STUDY.md` |
| [RAG_RETRIEVAL_STUDY](audit/RAG_RETRIEVAL_STUDY.md) | `py -3.10 -B -m cloud360.rag_retrieval_study` |
| [SUPPLY_CHAIN](audit/SUPPLY_CHAIN.md) | `py -3.10 -B -m cloud360.supply_chain --markdown docs/audit/SUPPLY_CHAIN.md` |
| [Comparativo com a baseline](audit/REAUDITORIA_COMPARATIVO.md) | consolidado ao fim da reauditoria |
