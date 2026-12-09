# Relatório de saúde do modelo · Credit Risk Lifecycle Lab

Execução `cloud360-credit-risk-59706b2b1a91` · status **PASS_WITH_FINDINGS** · commit `5347e48` (árvore com alterações) · 2026-12-09T01:29:06+00:00

Gerado por `py -3.10 -B -m cloud360.credit_risk_proof`. Dois objetos, nunca misturados: o champion público do RiskCredit (UCI Taiwan 2005, PD de mês seguinte), só em avaliação offline e mantido em `PendingManualApproval`; e a família sintética `lab-scorecard` (PD de 12 meses), a única servida, aprovada por identidade de laboratório, promovida e revertida. Nenhum dado de cliente real.

| Cenário | Status | Conclusão |
|---|---|---|
| E00 · Baseline congelado: paridade, reprodução de métricas, SHAP e export | PASS_WITH_FINDINGS | Métricas reportadas reproduzidas com \|Δ\| < 1e-6 e paridade golden aprovada; os achados são de desenho/narrativa, não de execução. |
| E01 · Covariate drift sem mudança condicional | PASS | PSI alertou e a AUC não caiu: alerta de estabilidade é motivo para investigar população e política, não para retreinar. |
| E02 · Concept drift controlado (P(Y\|X) muda, P(X) e prevalência mantidas) | PASS | PSI ficou verde enquanto a AUC caiu: estabilidade de população não prova estabilidade do modelo. |
| E03 · Calibração: nível muda, ranking não | PASS | Recalibrar resolveu o nível sem mexer na ordem; retreinar não trouxe ganho material de ranking e custa mais governança. |
| E04 · Contrato de features e serving skew | PASS | O contrato falha fechado e a paridade golden detecta o skew de pré-processamento; o reparo é no pipeline, não um retreino. |
| E05 · Atraso de labels e maturidade | PASS | Antes da maturidade só PSI e qualidade são legítimos; o recomputo após a chegada dos labels é idempotente. |
| E06 · Leakage e validação temporal | PASS | Modelo 'bom demais' era vazamento e foi barrado antes do treino; a avaliação certa respeita o tempo e o embargo de maturação. |
| E07 · Estabilidade das explicações (SHAP) sob deslocamento de população | PASS | As atribuições mudaram com a população e com o background; comparar explicações exige mesmo modelo, escala e background, e a mudança descreve uso do modelo, não causa. |
| E08 · Fairness e política | PASS_WITH_FINDINGS | Proxy moderado: NO_FLAG; proxy forte: HUMAN_REVIEW_REQUIRED. Corrigir viés não é ajustar cutoff por grupo; é revisar variáveis-proxy, política e dados. |
| E09 · Impacto financeiro no mesmo horizonte | PASS_WITH_FINDINGS | Política e modelo afetam a perda por caminhos distintos; o cutoff ótimo depende de margem, custo e capital, não de 0,5. |
| E10 · Challenger, shadow e promoção governada | PASS | A promoção percorreu gate, shadow e aprovação independente; os bloqueios funcionaram e o modelo público pendente continuou fora. |
| E11 · Rollback e segurança do registry | PASS | O registry falhou fechado em todos os ataques e o rollback restaurou previsões de referência com trilha encadeada verificada. |
| E12 · Operação: latência do serving e custo do SHAP (in-process) | PARTIAL | Explicação em lote/amostra; incidente de infraestrutura e degradação estatística são monitorados por sinais diferentes. |
| E13 · Reprodutibilidade e dependências | PASS | Resultado reprodutível a partir dos pins e seeds. |

## Verificações da prova

| Verificação | Resultado |
|---|---|
| `scenarios_executed` | PASS |
| `no_scenario_failed` | PASS |
| `no_network_attempted` | PASS |
| `monitoring_windows_match_contract` | PASS |
| `riskcredit_stays_pending_manual_approval` | PASS |
| `frozen_baseline_reproduced` | PASS |
| `model_manifests_match_contract` | PASS |
| `registry_audit_chain_has_rollback` | PASS |
| `shap_plots_rendered` | PASS |
| `public_outputs_pass_privacy_scan` | PASS |

## Notas de método (declaradas, não escondidas)

- **E06 foi redesenhado antes da execução de evidência.** Na primeira versão (execução de desenvolvimento, não registrada como evidência), o ganho do vazamento ficou em 0,049, abaixo do limiar de 0,05 fixado antes, e o drift temporal estava confundido com a mudança de regime. O desenho mudou (vazamento = proxy do alvo observado na maturação, com 10% de ruído; conceito que se afasta do modelo antigo); os critérios não mudaram.
- **E08 com proxy moderado não sinalizou (AIR ≈ 0,95).** O resultado foi mantido; a variante com proxy forte exige revisão humana. Ausência de alerta num cenário não prova ausência de viés.
- **O lab-scorecard v1.0.0 superestima a PD** (O/E ≈ 0,81, ECE ≈ 0,06 na referência), achado registrado no E00.
- **E12 é PARTIAL:** latência medida em processo local, sem rede, fila nem concorrência real; não é SLO de produção.
- O RiskCredit prevê inadimplência **no mês seguinte**; qualquer comparação com PD de 12 meses exige conversão de horizonte explícita (1-(1-p)^t sob hazard constante), nunca multiplicar por 12.

Resultados completos e limitações por cenário: [SCENARIO_RESULTS.json](SCENARIO_RESULTS.json). Leitura guiada: material de estudo local, fora do repositório público.
