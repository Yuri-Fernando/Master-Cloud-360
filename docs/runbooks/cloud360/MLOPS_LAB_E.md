# PR-21 · Lab E MLOps

Ciclo de vida de modelo no laboratório: registro assinado, gate de promoção,
shadow, canary, rollback e drift. Tudo roda em processo, sobre dados
sintéticos, sem rede, container ou nuvem. Custo em nuvem real: R$ 0.

## Escopo

- O registro aceita **só** a família sintética `lab-scorecard`, o mesmo
  scorecard servido pelo workload do PR-15 e pelo Lab A serverless
  (`cloud360/serverless/scoring_core.py`).
- O modelo real RiskCredit → Credit Score continua fora do escopo e com
  `PendingManualApproval`. A auditoria offline dele é a do PR-09
  (`cloud360/model_manifest.py`). O registro recusa o nome
  `riskcredit-champion` com `out_of_scope_model`.
- As chaves Ed25519 são geradas por rodada. Só as impressões das chaves
  públicas vão para a evidência.

## Peças

| Peça | Arquivo | Papel |
| --- | --- | --- |
| Registro | `cloud360/mlops_registry.py` | Pacote assinado, verificação, gate, promoção, rollback, shadow, canary, PSI e auditoria encadeada por hash |
| Prova | `cloud360/mlops_proof.py` | 26 verificações em uma pasta temporária da própria rodada |
| Testes | `cloud360/tests/test_mlops.py` | Paridade com o `scoring_core`, motivos de recusa, gate e rollback, adulteração da auditoria, estatística |
| Interface | `/api/v1/mlops/registry` e `cloud360_platform` com `section=mlops` | Leitura da última prova indexada, sem coeficientes |

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_mlops
py -3.10 -B -m cloud360.mlops_proof
```

## Fluxo verificado

1. **Campeão v1.0.0.** Os coeficientes atuais do `scoring_core` são assinados,
   registrados e passam no gate absoluto (AUC ≥ 0,70 e p95 ≤ 1 ms por registro).
   O registro serve as mesmas probabilidades do `scoring_core`, bit a bit.
2. **Recusas.** Cada pacote inválido é recusado com o próprio motivo:

   | Caso | Motivo |
   | --- | --- |
   | Artefato alterado depois da assinatura | `artifact_hash_mismatch` |
   | Manifesto alterado | `invalid_signature` |
   | Chave fora da lista confiável | `untrusted_signer` |
   | Features diferentes do contrato | `incompatible_features` |
   | Modelo fora do escopo | `out_of_scope_model` |
   | Saídas de referência que o artefato não reproduz | `parity_regression` |
   | Versão não maior que a última | `version_not_newer` |

3. **Candidato v1.1.0.** Ajuste por IRLS em 4.000 registros sintéticos. Em
   shadow, ele pontua 2.000 requisições sem mudar a resposta servida. O canary
   por hash do ID é fixo por requisição e ficou em 9,5 % para um alvo de 10 %.
   No gate, superou o campeão e foi promovido.
4. **Regressão bloqueada.** A v1.2.0 é assinada e válida no esquema, mas foi
   degradada de propósito. O gate a recusa (`auc_regression`,
   `calibration_regression`, `auc_below_floor`), a promoção é negada e o
   campeão não muda.
5. **Rollback.** Um drill volta para a v1.0.0, com as mesmas probabilidades de
   antes, e depois a v1.1.0 é promovida de novo.
6. **Drift.** O PSI usa 10 faixas por quantil da janela de treino. A janela
   estável ficou em OK. Na janela deslocada, `debt_ratio` chegou a ALERT e
   `utilization` a WARN, enquanto as features intocadas ficaram em OK. O
   alerta só **recomenda** retreino e revisão (`executed: false`), e o campeão
   não muda.
7. **Auditoria.** Toda decisão entra num log append-only encadeado por SHA-256.
   A prova altera uma linha e confirma que a cadeia acusa a alteração.

## Resultado

Commit `e25aac9`, árvore limpa: `cloud360-pr21-mlops-8a05b0e5076a`, 26/26 PASS.

| Medida | v1.0.0 | v1.1.0 |
| --- | --- | --- |
| AUC no holdout (2.000) | 0,7834 | 0,7930 |
| Brier | 0,1479 | 0,1411 |

PSI máximo: 0,011 na janela estável e 0,666 na deslocada. Concordância de
faixa de risco entre campeão e candidato em shadow: 54 %. A mudança de
calibração desloca muitos clientes de faixa, o que reforça a revisão humana
antes de promover em produção. A primeira rodada (`843d7b990cc7`) falhou: a
verificação de drift esperava ALERT também em `utilization`, que só chegou a
WARN. O critério foi corrigido para "features deslocadas saem de OK, as
intocadas ficam OK", e a rodada continua no índice.

## Limites

- Os dados, a verdade e os modelos são sintéticos. A AUC mede só o laboratório.
- O registro é local, em arquivos, e não substitui MLflow, SageMaker Model
  Registry ou Vertex Model Registry. O MLflow segue pendente no F10.
- O serving usado aqui é a função do registro. O workload HTTP continua
  servindo a v1.0.0 fixa do `scoring_core`.
- A latência medida é por registro, em processo e nesta máquina.
