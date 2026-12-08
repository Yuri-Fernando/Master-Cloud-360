# Estudo experimental do AIOps (REAUDITORIA §5)

Execução `cloud360-aiops-study-06605d9bbf1a` · status **PASS_WITH_FINDINGS** · commit `36af71d` (árvore com alterações) · 2026-12-08T17:41:45+00:00

Gerado por `py -3.10 -B -m cloud360.aiops.study`. As partes A a D usam **dados sintéticos**: descrevem estes geradores e não são desempenho em produção. A parte E lê só artefatos de execuções anteriores cujo SHA-256 confere. Nada aqui acessa a VPS, uma nuvem ou um contêiner.

## Verificações

| Verificação | Resultado |
|---|---|
| `floor_study_covers_kinds_and_resources` | PASS |
| `flat_low_signal_is_silent_with_floor` | PASS |
| `deployed_rule_not_worse_than_previous` | PASS |
| `incident_catalogue_has_22_scenarios` | PASS |
| `forecast_split_has_no_leakage` | PASS |
| `vps_watch_never_executes` | PASS |
| `vps_watch_ignores_flat_disk` | PASS |
| `remediation_policy_blocks_out_of_sandbox_and_shell` | PASS |
| `remediation_audit_chain_verified` | PASS |
| `both_oracle_drills_preserved_and_verified` | PASS |
| `drill_numbers_match_preserved_record` | PASS |
| `local_evidence_verified` | PASS |

## A. EFFECT_FLOOR

700 séries (14 tipos × 5 recursos × 10 sementes), 1 ponto por minuto, 6 h cada. Dois rótulos: **anomalia** (todo desvio injetado) e **acionável** (only deviations that cross the limit within 240 min; alarms on the other deviations are false pages). O rótulo é conferido na própria série: 8 janelas desenhadas para cruzar o limite não o cruzaram no horizonte e contam como não acionáveis.

| Política | Família | F1 acionável | Recall acionável | Precisão acionável | Alarmes falsos/1000 pts | Séries estáveis com alarme | MTTD médio (min) | Recall anomalia | Custo ms/1000 pts |
|---|---|---|---|---|---|---|---|---|---|
| `static` | traditional | 0.9979 | 99.6 % | 100.0 % | 0.0 | 0.0 % | 114.4274 | 48.2 % | 0.393 |
| `watch_floor_0.5_effect_0.05` | watch_rule | 0.9107 | 100.0 % | 83.6 % | 0.1984 | 10.9 % | 113.9545 | 58.4 % | 1.56 |
| `watch_floor_0.6` | watch_rule | 0.9043 | 100.0 % | 82.5 % | 0.2143 | 10.9 % | 113.9545 | 58.4 % | 1.541 |
| `watch_floor_0.7` | watch_rule | 0.9043 | 100.0 % | 82.5 % | 0.2143 | 10.9 % | 113.9545 | 58.4 % | 1.512 |
| `static_warn_80` | traditional | 0.8896 | 100.0 % | 80.1 % | 0.2579 | 12.7 % | 81.8595 | 60.0 % | 0.433 |
| `adwin` | online_change | 0.8462 | 98.8 % | 74.0 % | 0.996 | 32.8 % | 39.6778 | 69.4 % | 61.724 |
| `watch_floor_0.5` | watch_rule | 0.8402 | 100.0 % | 72.4 % | 0.3849 | 11.3 % | 113.9545 | 58.4 % | 1.483 |
| `watch_effect_0.1` | statistical | 0.8196 | 100.0 % | 69.4 % | 0.4683 | 24.2 % | 105.6901 | 70.6 % | 1.583 |
| `watch_floor_0.4` | watch_rule | 0.8037 | 100.0 % | 67.2 % | 0.5 | 12.2 % | 112.3306 | 58.6 % | 1.469 |
| `watch_effect_0.05` | statistical | 0.7815 | 100.0 % | 64.1 % | 0.5992 | 32.8 % | 104.0 | 78.4 % | 1.658 |
| `page_hinkley` | online_change | 0.7818 | 100.0 % | 64.2 % | 2.4405 | 62.9 % | 21.1322 | 90.2 % | 0.867 |
| `watch_floor_0.3` | watch_rule | 0.6772 | 100.0 % | 51.2 % | 0.9762 | 22.3 % | 112.3182 | 67.4 % | 1.449 |
| `forecast_breach_4h` | predictive | 0.6683 | 100.0 % | 50.2 % | 1.1032 | 23.8 % | 31.7562 | 60.0 % | 84.569 |
| `watch_floor_0.5_or_forecast` | watch_rule | 0.6331 | 100.0 % | 46.3 % | 1.2738 | 24.2 % | 31.7355 | 60.0 % | 0.07 |
| `watch_effect_0.05_or_forecast` | statistical | 0.6064 | 100.0 % | 43.5 % | 1.504 | 45.6 % | 29.2231 | 80.0 % | 0.051 |
| `watch_floor_0.0` | watch_rule | 0.566 | 100.0 % | 39.5 % | 1.631 | 36.9 % | 103.7521 | 80.4 % | 1.502 |
| `zscore` | statistical | 0.5568 | 67.4 % | 47.5 % | 0.7381 | 36.9 % | 4.8589 | 64.6 % | 10.475 |
| `dynamic_threshold` | statistical | 0.3131 | 35.1 % | 28.2 % | 0.877 | 43.2 % | 2.5765 | 46.4 % | 4.042 |
| `mad` | statistical | 0.2896 | 64.9 % | 18.6 % | 2.8571 | 39.7 % | 7.7516 | 63.4 % | 0.352 |
| `isolation_forest` | ml | 0.2731 | 98.4 % | 15.9 % | 5.5159 | 83.0 % | 8.0966 | 89.0 % | 491.639 |
| `ewma_and_mad` | statistical | 0.1778 | 26.9 % | 13.3 % | 1.631 | 36.9 % | 1.4923 | 45.0 % | 0.788 |
| `ewma` | statistical | 0.1824 | 38.8 % | 11.9 % | 2.6984 | 62.0 % | 18.0851 | 54.4 % | 0.368 |

Melhor no rótulo acionável: `static`. Regra adotada na VPS: `watch_floor_0.5_effect_0.05` (antes: `watch_floor_0.5`; ganho de F1 0.0705); diferença para a melhor: 0.0872. O desempate usa menos alarmes falsos e depois a regra mais simples.

F1 acionável por tipo de recurso:

| Política | cpu | memory | disk | connections | queue_depth |
|---|---|---|---|---|---|
| `static` | 1.0 | 1.0 | 1.0 | 0.9895 | 1.0 |
| `static_warn_80` | 0.9138 | 0.9091 | 0.8852 | 0.887 | 0.8522 |
| `watch_floor_0.0` | 0.7891 | 0.7857 | 0.7761 | 0.2857 | 0.6154 |
| `watch_floor_0.5` | 0.9153 | 0.9107 | 0.9091 | 0.6369 | 0.9091 |
| `watch_floor_0.5_effect_0.05` | 0.9153 | 0.9107 | 0.9091 | 0.9091 | 0.9091 |
| `watch_effect_0.05` | 0.7945 | 0.7857 | 0.7761 | 0.7794 | 0.7704 |
| `watch_floor_0.5_or_forecast` | 0.6982 | 0.6867 | 0.6506 | 0.5283 | 0.6296 |
| `forecast_breach_4h` | 0.7052 | 0.6867 | 0.6506 | 0.6627 | 0.6341 |

Detecção por tipo de sinal (rótulo anomalia):

| Tipo | `static` | `static_warn_80` | `watch_floor_0.0` | `watch_floor_0.5` | `watch_floor_0.5_effect_0.05` | `watch_effect_0.05` | `watch_floor_0.5_or_forecast` | `forecast_breach_4h` |
|---|---|---|---|---|---|---|---|---|
| constant_low | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 34 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 |
| low_variance | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 74 | 0/0 · falsos 43 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 43 | 0/0 · falsos 0 |
| noisy | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 1 | 0/0 · falsos 1 |
| seasonal | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 0 | 0/0 · falsos 146 | 0/0 · falsos 146 |
| gradual_trend | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 1 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 1 | 50/50 · falsos 0 | 50/50 · falsos 0 |
| spike_high | 49/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 |
| spike_low | 0/50 · falsos 0 | 0/50 · falsos 0 | 50/50 · falsos 16 | 0/50 · falsos 0 | 0/50 · falsos 0 | 50/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 |
| regime_low | 0/50 · falsos 0 | 0/50 · falsos 0 | 50/50 · falsos 72 | 0/50 · falsos 0 | 0/50 · falsos 0 | 50/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 |
| regime_high | 0/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 4 | 50/50 · falsos 4 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 |
| progressive_saturation | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 1 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 |
| leak_low_slow | 0/50 · falsos 0 | 0/50 · falsos 0 | 10/50 · falsos 33 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 |
| leak_low_fast | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 16 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 | 50/50 · falsos 0 |
| failure_no_saturation | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 | 0/50 · falsos 0 |
| seasonal_growth | 42/50 · falsos 0 | 50/50 · falsos 0 | 42/50 · falsos 0 | 42/50 · falsos 0 | 42/50 · falsos 0 | 42/50 · falsos 0 | 50/50 · falsos 72 | 50/50 · falsos 72 |

## B. Catálogo de incidentes

22 cenários × 10 sementes = 220 execuções sobre 11 serviços (gateway, três réplicas de API, PostgreSQL, Redis, fila, worker, modelo, feature store e host). Incidente declarado quando a condição de alarme persiste 3 pontos (alarme por 7 pontos com a cauda de 5 da regra), sem usar o gabarito. A linha de base sem IA usa só limites estáticos e culpa o primeiro serviço a alarmar.

| Cenário | Detecção | MTTD médio (s) | RCA top-1 | RCA top-3 | RCA top-1 com piso de efeito | Base estática: detecção / top-1 | 1ª anomalia top-1 | Declarações falsas (regra / efeito / base) | Extra |
|---|---|---|---|---|---|---|---|---|---|
| cpu_saturation | 100.0 % | -60.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 90.0 % | 8 / 7 / 0 |  |
| memory_pressure | 100.0 % | -12.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 100.0 % | 6 / 6 / 0 |  |
| memory_leak | 100.0 % | 3576.0 | 80.0 % | 80.0 % | 80.0 % | 100.0 % / 100.0 % | 80.0 % | 5 / 3 / 0 |  |
| disk_saturation | 100.0 % | 1344.0 | 80.0 % | 100.0 % | 66.7 % | 90.0 % / 77.8 % | 80.0 % | 7 / 4 / 0 |  |
| latency_increase | 100.0 % | 0.0 | 90.0 % | 100.0 % | 90.0 % | 100.0 % / 100.0 % | 80.0 % | 5 / 3 / 0 |  |
| http_errors_after_deploy | 100.0 % | -24.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 100.0 % | 3 / 3 / 1 |  |
| database_failure | 100.0 % | -12.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 70.0 % | 5 / 4 / 1 |  |
| connection_exhaustion | 100.0 % | 1590.0 | 70.0 % | 80.0 % | 70.0 % | 100.0 % / 100.0 % | 50.0 % | 4 / 3 / 0 |  |
| container_crash | 100.0 % | -24.0 | 90.0 % | 100.0 % | 90.0 % | 100.0 % / 100.0 % | 90.0 % | 4 / 4 / 1 |  |
| replica_down | 100.0 % | 0.0 | 70.0 % | 90.0 % | 70.0 % | 100.0 % / 100.0 % | 90.0 % | 2 / 2 / 0 | réplica saudável ou host culpado: 20.0 % |
| deployment_failure | 100.0 % | -18.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 100.0 % | 9 / 9 / 0 |  |
| cache_failure | 100.0 % | -6.0 | 90.0 % | 100.0 % | 90.0 % | 100.0 % / 100.0 % | 90.0 % | 2 / 1 / 0 |  |
| queue_backlog | 100.0 % | 0.0 | 90.0 % | 100.0 % | 90.0 % | 100.0 % / 100.0 % | 100.0 % | 6 / 5 / 0 |  |
| consumer_failure | 100.0 % | -6.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 100.0 % | 8 / 7 / 1 |  |
| dependency_failure | 100.0 % | -6.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 90.0 % | 3 / 3 / 0 |  |
| model_degradation | 100.0 % | 1206.0 | 90.0 % | 90.0 % | 90.0 % | 100.0 % / 100.0 % | 90.0 % | 3 / 3 / 0 |  |
| data_drift | 100.0 % | 1164.0 | 90.0 % | 100.0 % | 90.0 % | 100.0 % / 100.0 % | 90.0 % | 5 / 5 / 0 |  |
| simultaneous_failures | 100.0 % | -6.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 100.0 % | 5 / 3 / 0 |  |
| incident_propagation | 100.0 % | -24.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 80.0 % | 8 / 7 / 0 |  |
| stable_no_incident | n/d | - | n/d | n/d | n/d | n/d / n/d | n/d | 7 / 6 / 0 |  |
| spontaneous_recovery | 100.0 % | -6.0 | 100.0 % | 100.0 % | 100.0 % | 70.0 % / 100.0 % | 100.0 % | 4 / 4 / 0 | recuperação observada: 90.0 % (efeito: 90.0 %) |
| recovery_after_remediation | 100.0 % | -24.0 | 100.0 % | 100.0 % | 100.0 % | 100.0 % / 100.0 % | 100.0 % | 5 / 4 / 0 | recuperação observada: 100.0 % (efeito: 100.0 %); remediação: {'clear_fault_injection:executed': 10} |

| Totais (cenários com incidente) | Regra da VPS | Regra + piso de efeito | Base estática |
|---|---|---|---|
| Detecção | 100.0 % | 99.5 % | 98.1 % |
| RCA top-1 | 92.4 % | 91.9 % | 99.0 % |
| RCA top-3 | 97.1 % | 97.1 % | 100.0 % |
| 1ª anomalia top-1 | 89.0 % | 89.0 % | 96.1 % |
| Execuções com declaração falsa | 41.9 % | 36.7 % | 1.9 % |
| Incidente falso no cenário estável | 70.0 % | 60.0 % | 0.0 % |
| MTTD médio (s) | 412.0 | 482.3 | 641.7 |
| Declarações falsas | 107 | 90 | 4 |

Com a semântica crua da regra (qualquer alarme mantido por 5 pontos abre incidente), o cenário estável abriu incidente falso em 100.0 % das execuções: um pico benigno de um ponto em latência ou erros dispara EWMA e MAD juntos, e a cauda de 5 pontos o mantém. `vps_watch.analyse` passa ao RCA todo sinal anômalo na cauda, sem persistência; neste catálogo isso contaminava os inícios e derrubava o RCA, por isso o estudo exige a persistência também para os inícios.

## D. Calibração do RCA

Regra da VPS:

| Faixa de confiança da 1ª hipótese | n | top-1 |
|---|---|---|
| <0.30 | 97 | 89.7 % |
| 0.30-0.50 | 74 | 96.0 % |
| >=0.50 | 39 | 92.3 % |
| marcadas "hipóteses próximas" | 27 | 81.5 % |
| sem a marca | 183 | 94.0 % |

## C. Previsão de saturação e capacidade

7 famílias × 10 sementes, horizonte de 15 passos. Resíduos do intervalo vêm só das origens [300, 435]; o teste usa as origens [450, 585] (sem vazamento: True). É avaliação retrospectiva com origem móvel, não previsão prospectiva.

| Família | MASE naive | MASE seasonal_naive | MASE moving_average | MASE linear_trend | MASE holt | Melhor | Cobertura 90 % do melhor |
|---|---|---|---|---|---|---|---|
| cpu_seasonal_trend | 1.7803 | 4.7752 | 3.4066 | 5.3288 | 1.5508 | `holt` | 87.1 % |
| memory_leak | 1.328 | 14.8161 | 2.7809 | 0.7348 | 0.8905 | `linear_trend` | 89.3 % |
| queue_growth | 2.1088 | 26.0132 | 5.3632 | 0.829 | 0.8785 | `linear_trend` | 91.0 % |
| traffic_growth | 2.4741 | 3.9589 | 5.4279 | 8.4645 | 2.2623 | `holt` | 79.2 % |
| latency_creep | 1.8523 | 21.1144 | 4.5383 | 0.9427 | 0.9458 | `linear_trend` | 85.6 % |
| connection_exhaustion | 1.3436 | 8.48 | 1.8598 | 1.7129 | 1.5034 | `naive` | 91.3 % |
| flat_noise | 0.9902 | 0.9828 | 0.717 | 0.7252 | 0.8794 | `moving_average` | 88.0 % |

| Antecedência da saturação | Origens com cruzamento no horizonte | Aviso a tempo | Erro mediano (passos) | Aviso falso |
|---|---|---|---|---|
| `linear_trend` | 553 | 38.0 % | 23.0 | 15.6 % de 167 |
| `holt` | 553 | 49.2 % | 28 | 9.6 % de 167 |

| Réplicas para a próxima hora | Exato | Abaixo do necessário | Acima |
|---|---|---|---|
| `naive` | 49.2 % | 50.8 % | 0.0 % |
| `seasonal_naive` | 50.0 % | 50.0 % | 0.0 % |
| `moving_average` | 31.5 % | 60.8 % | 7.7 % |
| `linear_trend` | 7.7 % | 53.8 % | 38.5 % |
| `holt` | 31.5 % | 33.9 % | 34.6 % |

## E. Evidências reais e locais

### Simulados de indisponibilidade na VPS Oracle

- `cloud360-aiops-vps-drill-f92f9fb5db5c` · FAIL · artefato verificado: True · tempos após o `docker stop` (s): {'prometheus_sees_up_0': 30.2, 'alert_pending': 30.3, 'aiops_detected': 31.1, 'alert_firing': 318.0, 'showcase_healthy': 330.1, 'alert_resolved': 340.2}
- `cloud360-aiops-vps-drill-0638d2213f2f` · PASS · artefato verificado: True · tempos após o `docker stop` (s): {'prometheus_sees_up_0': 30.3, 'alert_pending': 30.4, 'aiops_detected': 31.5, 'alert_firing': 318.4, 'showcase_healthy': 331.0, 'alert_resolved': 341.1}

Valores preservados do registro: {'mttd_prometheus_s': 41.9, 'mttd_aiops_s': 43.1, 'alert_firing_s': 330.0, 'downtime_s': 331.0} (t=0 no início do comando, 11,6 s antes da parada). O Prometheus viu a queda 1.2 s antes do AIOps. A regra `Cloud360ShowcaseDown` tem `for: 5m`; o intervalo de 286.9 s entre o AIOps e o disparo é explicado em 100.0 % pela persistência da regra (pendente observado 288.0 s antes do disparo; amostragem do simulado a cada 15 s). the alert went pending as soon as Prometheus saw up==0 and fired only after the rule's 'for: 5m' hold; the AIOps check runs after Prometheus reports up==0, so it cannot be faster than the scrape: its 1.2 s is analysis time, and its lead over the alert comes from the hold, not from faster collection.

### Remediação, autocorreção, rollback e failover locais

| Grupo | Verificações aprovadas | Taxa |
|---|---|---|
| remediation | 17/17 | 100.0 % |
| self_healing | 24/29 | 82.8 % |
| rollback | 9/10 | 90.0 % |
| failover | 19/20 | 95.0 % |
| autoscaling | 3/3 | 100.0 % |

Execuções lidas: 24; rejeitadas por hash: 0.

### Regra da VPS

Queda sintética passada por `vps_watch.analyse`: decisões ['blocked_by_policy'], nenhuma execução (True); disco plano em 26 %: normal.

## Métricas não medidas

- **mtta**: sem registro de reconhecimento humano: nenhum plantão real foi simulado
- **mttr_real**: o único incidente real (simulado da vitrine) foi restaurado por comando do operador após o disparo; o AIOps na VPS só recomenda, então não há MTTR de remediação automática a medir
- **recurrence**: não há histórico de produção; reincidência exige meses de incidentes reais
- **slo_impact_real**: a vitrine não tem tráfego de usuários; o impacto em SLO só existe nos cenários sintéticos e locais

## Achados

- EFFECT_FLOOR: a melhor política no rótulo acionável foi static (diferença de F1 0.0872 para a regra adotada watch_floor_0.5_effect_0.05); o caminho estatístico não acrescentou detecção acionável nem antecedência em sinais de saturação (MTTD 114.4274 contra 113.9545 min), só alarmes falsos; a recomendação é tratá-lo como informativo nesses sinais, sem mudança automática
- EFFECT_FLOOR: anomalia em baixa utilização detectada em 0/50 (spike_low); é o custo de não paginar sinais longe do limite
- EFFECT_FLOOR: anomalia em baixa utilização detectada em 0/50 (regime_low); é o custo de não paginar sinais longe do limite
- EFFECT_FLOOR: anomalia em baixa utilização detectada em 0/50 (leak_low_slow); é o custo de não paginar sinais longe do limite
- RCA connection_exhaustion: top-1 0.7 (top-3 0.8); hipótese mais citada ['postgres']
- RCA replica_down: top-1 0.7 (top-3 0.9); hipótese mais citada ['api-2']
- cenário estável stable_no_incident: incidente falso em 0.7 das execuções
- regra da VPS no catálogo multisserviço: declaração falsa em 41.9 % das execuções contra 1.9 % da base estática (detecção 100.0 % contra 98.1 %)
- previsão traffic_growth: intervalo de 90 % cobriu 0.7924 no teste (holt)
