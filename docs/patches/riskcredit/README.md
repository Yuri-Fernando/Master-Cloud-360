# Patch P0 do RiskCredit — preparado localmente, **não aplicado**

Pin de origem: `6f9f0cb8284ef5f6926052800b3e4a1dddc619eb`. O repositório RiskCredit não foi alterado; aplicar
o patch é decisão do dono. Patch: [`0001-p0-selection-on-validation-horizon-served-hash.patch`](0001-p0-selection-on-validation-horizon-served-hash.patch).
São 3 arquivos, com 23 inserções e 6 remoções.

## O que muda

| Problema (auditado em `cloud360/credit_risk/riskcredit_p0.py`) | Correção no patch |
|---|---|
| O champion era escolhido com métricas do **teste**, o que causa a maldição do vencedor | A seleção passa a usar um split de validação de 25% retirado do treino, estratificado e com a mesma semente. Os challengers são reajustados no treino completo e o teste é lido uma única vez, só para reportar o escolhido |
| O card chama o modelo de `riskcredit-pd-12m`, mas o alvo é default no **mês seguinte** | O card passa a declarar `model_name: riskcredit-pd-1m` e `target_horizon_months: 1` |
| O bloco `economics` diz "horizonte de 12 meses" sobre uma PD de 1 mês | O comentário avisa que as taxas são anuais e que é preciso converter para o horizonte da PD antes de combinar |
| `artifact_sha256` é o hash do `model.tar.gz`, que contém um pickle. Os bytes servidos (`xgboost-model.json`) não aparecem no card | `served_artifacts_sha256` com o hash de cada arquivo servido, verificável sem unpickle |

## Validação local (cópia do pin em diretório temporário fora do repositório)

- `git apply --check` limpo contra os bytes do pin, extraídos com `git archive` e com CRLF preservado.
- Suíte do próprio RiskCredit com o patch: **40 passed**.
- `run_pipeline_v3.py` corrigido rodou de ponta a ponta em 48 s. O champion escolhido na validação foi o **xgboost**,
  com Gini de validação 0,585 contra 0,523 do scorecard. O `xgboost-model.json` reajustado tem o **mesmo SHA-256** do pin
  (`50830ac7…`): corrigir o protocolo não mudou o modelo servido, mudou só a honestidade da métrica de teste.
- O card exportado traz `served_artifacts_sha256["xgboost-model.json"]`, igual ao hash do arquivo servido.

## Pendências do dono

1. Aplicar ou não o patch no RiskCredit.
2. O renome `riskcredit-pd-1m` exige atualizar no mesmo ciclo o Credit Score (consumidor) e o registry do Master,
   que hoje recusa o modelo por `out_of_scope_model` e continuaria recusando.
3. Escolher como alinhar a economia ao horizonte. Uma opção é converter a PD para 12 meses com a ponte de hazard
   constante, que é uma premissa. A outra é usar as taxas mensais.
4. A aprovação continua `PendingManualApproval`. Nada neste patch aprova o modelo.
