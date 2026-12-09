# Roteiro de demonstração · 2, 10 e 30 minutos

Só material público e sintético. Nada de nuvem real; nenhum serviço precisa estar ligado. **Fallback offline:**
[MODEL_HEALTH_REPORT.md](MODEL_HEALTH_REPORT.md), [figures/](figures/) e o `run_id` em
[SCENARIO_RESULTS.json](SCENARIO_RESULTS.json), caso o dashboard não abra.

## Preparação (véspera, ≈ 10 min)

```powershell
py -3.10 -B -m unittest cloud360.tests.test_credit_metrics cloud360.tests.test_credit_risk_lab   # testes
py -3.10 -B -m cloud360.credit_risk_proof                                                        # ≈ 4 min, gera a evidência
py -3.10 -B -m cloud360.dashboard                                                                # dashboard local (loopback)
```
Abra a seção **Crédito**. Feche abas com qualquer material privado.

## 2 minutos (sem computador)

A história do [guia §2](INTERVIEW_STUDY_GUIDE.md#2-história-de-2-minutos-sem-computador) e três frases de prova:
"reproduzi a avaliação do modelo público com diferença menor que 1e-6; mostrei que PSI verde não garante modelo
estável (AUC 0,749 → 0,667 com PSI 0,004); e o registry recusa promover o modelo cuja aprovação manual está
pendente."

## 10 minutos (com dashboard)

| Tempo | O que mostrar | O que dizer |
|---|---|---|
| 0–1 | Esta página e o guia §1 | Trajetória; o que é experiência e o que é portfólio |
| 1–2 | Manifesto do champion (seção Crédito, fato "Champion RiskCredit") | Alvo de **mês seguinte**, nome `pd-12m`, `PendingManualApproval`/HIGH: primeiro entendo o que o modelo é |
| 2–4 | E00 e E03 na tabela | Métricas reproduzidas com IC; AUC alto não basta: calibração e recalibração sem mudar a ordem |
| 4–6 | Janelas de monitoramento; `figures/shap_beeswarm.png`, `shap_drift_compare.png`; E05 | PSI de população × desempenho maduro; label atrasado vira `NOT_YET_MATURED`, não zero; SHAP descreve uso do modelo |
| 6–7 | E09 | EL = PD×LGD×EAD no mesmo horizonte; cutoff pela economia; cauda cresce com correlação |
| 7–9 | E10, E11 e "Trilha do registry" | Shadow, aprovação independente, recusas, revisão vencida bloqueia promoção, rollback para 1.0.0 |
| 9–10 | "Notas de método" no relatório | Limites: sintético, em processo, E06 redesenhado, E12 parcial; próximos passos |

## 30 minutos (quadro branco)

1. Desenhe o fluxo do [ARCHITECTURE.md](ARCHITECTURE.md) (pins → adaptador → serving → eventos → labels →
   janelas → decisão → registry).
2. Escreva a fórmula do PSI e as três regras (bins da referência, missing, suavização).
3. Escreva o SQL point-in-time ([guia §9](INTERVIEW_STUDY_GUIDE.md#9-sql-join-point-in-time-e-maturação)).
4. Faça os exercícios 1, 2, 6 e 9 do [guia §8](INTERVIEW_STUDY_GUIDE.md#8-exercícios-numéricos-com-gabarito).
5. Caso "assumi o modelo hoje" ([guia §6](INTERVIEW_STUDY_GUIDE.md#6-caso-assumi-um-modelo-existente-hoje-estudo-de-caso)).

## Não fazer na demo

Abrir repositório privado; citar números de cliente; ligar nuvem real; dizer "produção" ou "aprovado".
