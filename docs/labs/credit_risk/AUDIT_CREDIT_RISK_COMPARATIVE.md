# Auditoria comparativa · Credit Risk Lifecycle Lab

Baseline informada: commit `b8387d0` (fechamento da reauditoria). Estado verificado localmente antes desta etapa:
`cfe6fbc` (prova de pins). Esta etapa: commits a partir de `5347e48`. Evidência: índice
`credit_risk_2026_12_08` (três execuções preservadas: `6609166e8b33`, `fdaee06d6deb`, `59706b2b1a91`, todas
`PASS_WITH_FINDINGS`) e `repo_pins_2026_12_08`.

## Antes × depois

| Dimensão | Antes (`b8387d0`/`cfe6fbc`) | Depois |
|---|---|---|
| Métricas do RiskCredit | reportadas no README do repositório, não reproduzidas aqui | reproduzidas a partir dos bytes do pin, \|Δ\| < 1e-6, IC por bootstrap, paridade golden 25/25 |
| Paridade produtor/consumidor | não verificada | modelo do RiskCredit = cópia servida do Credit Score (SHA-256), testada com adulteração |
| Explicabilidade | gráficos no repositório upstream | SHAP com aditividade 3e-6, base em log-odds documentada, estabilidade sob deslocamento (E07) |
| Monitoramento | registry e drift genéricos do Cloud 360 | política de crédito versionada, maturidade de labels, PSI com bins de referência, ação sugerida |
| Governança | registry técnico (assinatura, gate, rollback) | + segregação de funções, revisão vencida, recusa do champion pendente, manifestos por contrato |
| Impacto financeiro | economia no RiskCredit (com horizonte inconsistente) | EL no mesmo horizonte, cutoff econômico, Vasicek/Kupiec, IFRS17 só como referência separada |
| Dashboard / MCP | sem seção de crédito | rota `/api/v1/credit-risk`, seção *Crédito*, MCP somente leitura |
| Testes | 354 + 10 aprovados (histórico informado) | cloud360 **405** OK (medido nesta etapa), tools 10 OK |
| Material de estudo | apostila anterior (tratava turnover como default) | guia de 34 perguntas, exercícios, SQL, roteiro de demo, notebooks 01–10, errata privada |

## Achados sobre o RiskCredit (upstream; **não alterado**, patch só com autorização)

| # | Achado | Severidade | Proposta de patch isolado |
|---|---|---|---|
| 1 | Nome `riskcredit-pd-12m`, alvo "default no mês seguinte"; economia supõe 12 meses | Alta (horizonte) | renomear para `pd-1m` ou converter com 1−(1−p)^12 e documentar a hipótese de hazard constante |
| 2 | Champion escolhido no mesmo teste em que é reportado (winner's curse) | Média | separar validação (escolha) e holdout intocado (relato) |
| 3 | PSI treino→teste em split aleatório (não mede estabilidade temporal) | Média | estabilidade entre períodos; UCI é transversal, então declarar o limite |
| 4 | `artifact_sha256` do card é o hash do `model.tar.gz` | Baixa | registrar também o hash do JSON nativo servido |
| 5 | Aprovação `PendingManualApproval`, risco HIGH, AIR idade ≤ 25 = 0,563 | Bloqueante para uso | manter fora de promoção; revisar proxies de idade e política |

## Definition of Done (TXT §23)

| # | Critério | Situação |
|---|---|---|
| 1 | Pin proof verdadeiro ou gap aberto | **Atendido**: 8 repositórios `PIN_LOCAL_VERIFIED`; remoto não consultado (gap declarado) |
| 2 | Contrato e vertical slice E2E verificados | **Atendido em processo**: dado → serving → eventos → labels → janelas → decisão → registry → rollback → dashboard → evidência. Serving em contêiner/emulador não reexecutado nesta etapa |
| 3 | Avaliação do modelo congelado (discriminação, calibração, PSI, SHAP, janelas, labels atrasados) | **Atendido** (E00–E07) |
| 4 | Impacto financeiro coerente e motores distintos | **Atendido com achados** (E09; IFRS17 separado) |
| 5 | Gates negativos e rollback sintético | **Atendido** (E10, E11: 7 recusas, revisão vencida, rollback) |
| 6 | RiskCredit HIGH/pendente preservado, sem inferência comercial | **Atendido** (check dedicado; recusa `out_of_scope_model`) |
| 7 | Dashboard com origem/status, sem dado privado | **Atendido** (view por SHA-256; teste de vazamento) |
| 8 | Testes e evidências reais, baseline preservada | **Atendido**; suíte completa verde |
| 9 | Roteiro, notebooks e estudo técnico | **Atendido** (ver `notebooks/credit_risk/`) |
| 10 | Recursos reais intactos, custo zero | **Atendido**: rede bloqueada na prova; nenhum contêiner/nuvem tocado |
| 11 | Riscos, limites e pendências do dono | [OWNER_DECISIONS.md](OWNER_DECISIONS.md) |

## Limites que continuam valendo

Dados sintéticos e UCI transversal (sem OOT verdadeiro); latência medida em processo (E12 `PARTIAL`); aprovador
é identidade de laboratório; E06 redesenhado antes da execução de evidência (declarado no relatório); fairness
com grupo sintético.
