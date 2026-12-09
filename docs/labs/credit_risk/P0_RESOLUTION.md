# Resolução P0 · Credit Risk Lifecycle Lab (2026-12-09)

Este documento fecha os achados da matriz E00–E13 que ficaram em `PASS_WITH_FINDINGS` ou `PARTIAL`. Os status
gravados em [`SCENARIO_RESULTS.json`](SCENARIO_RESULTS.json) são o resultado daquela execução e **não foram
reescritos**. Cada linha diz o que foi medido depois, onde está o código e o que continua aberto.

| Cenário | Achado original | O que foi feito | Status agora |
|---|---|---|---|
| **E00** | O champion RiskCredit foi escolhido com métricas do teste, sem holdout intocado. O nome diz 12 meses e o alvo é o mês seguinte | Medição em [`riskcredit_p0.py`](../../../cloud360/credit_risk/riskcredit_p0.py) com 6 candidatos e 30 divisões seleção/relato do mesmo teste. O otimismo médio do vencedor foi **0,0009** de AUC, com **p95 de 0,025**. Patch local [`docs/patches/riskcredit`](../../patches/riskcredit/README.md): seleção na validação do treino, card com `target_horizon_months: 1` e `served_artifacts_sha256` | **Resolvido por patch preparado, não aplicado.** Aplicar é decisão do dono |
| **E00** | Não existe OOT verdadeiro, porque a UCI é transversal | Declarado como impossível nos dados públicos. O desenho temporal com embargo de 12 meses foi demonstrado na família sintética (ver H1/H2 abaixo) | **Limitação estrutural.** Não se resolve sem dados com safra |
| **E08** | O grupo é sintético e a regra de 0,8 é só triagem. O AIR depende do cutoff | Sem mudança. Esses limites são do método, não erro de execução | **Aberto por natureza.** Um teste jurídico real exige dados e assessoria reais |
| **E09** | Premissas monetárias ilustrativas. O `configs/v3.yaml` declara economia de 12 meses sobre uma PD de 1 mês | O patch anota o conflito de horizonte no bloco `economics`. A ponte de hazard continua só como exemplo | **Parcial.** A escolha da conversão (PD para 12 meses ou taxas mensais) é decisão do dono |
| **E12** | Latência medida no próprio processo, sem rede nem contêiner | Validação isolada em [`isolated_serving.py`](../../../cloud360/credit_risk/isolated_serving.py), detalhada na próxima seção | **Continua PARTIAL.** Agora é isolado e reproduzível, mas sem fila, concorrência nem SLO de produção |

## Serving isolado do RiskCredit

O contêiner rodou com estas restrições:

- `--network none` e raiz `--read-only`;
- entradas montadas como somente leitura, com bytes vindos só dos pins;
- sem socket do Docker, com `no-new-privileges`;
- limite de 1 CPU e 1 GB.

Resultados da execução:

- O SHA-256 do `xgboost-model.json` foi verificado **antes** do load: `50830ac7…`. É o mesmo membro do `model.tar.gz` cujo hash está no card. Nenhum pickle foi carregado.
- Paridade golden: |Δ| = 3e-8. Paridade host × contêiner nas 9.000 linhas de teste: |Δ| = 0.
- Latência unitária em 1 CPU: p50 16,6 ms, p95 19,4 ms e p99 27,9 ms. O lote de 9.000 linhas levou 0,066 s.
- A conexão de socket falhou dentro do contêiner, o que confirma a rede ausente.
- Um modelo com 1 byte alterado foi recusado antes do load (exit 3, `hash_mismatch`).
- A aprovação continua `PendingManualApproval`.

## Hipóteses da validação temporal (família sintética, mudança de conceito no mês 12)

- **H1, pré-registrada:** "o split aleatório superestima o AUC no OOT". Foi **REFUTADA**. O AUC subiu de 0,766
  para 0,823, porque a mudança multiplica o peso de `utilization`, o que facilita a ordenação. O resultado foi
  mantido.
- **H2, pós-hoc:** "o split aleatório erra a calibração no OOT". O O/E foi de 0,99 no split aleatório e de 1,65 no
  OOT, um gap de 0,66. A hipótese foi confirmada numa semente independente (7), com gap de 0,63. Ela vale como
  pós-hoc confirmada, não como pré-registrada.
- O modelo treinado só com coortes maduras (embargo) tem O/E de 2,46 no OOT. Esse é o custo real da maturação. O
  split aleatório esconde esse custo, porque usa rótulos que não existiriam na data da decisão.

## DDuas (privado)

O patch e o harness sintético ficam em `_private/cloud360/credit_risk/` e não entram no Git. O repositório de
origem não foi alterado. O material público não contém nenhum nome de campo, número ou trecho do cliente.
