# PR-09 · Manifesto RiskCredit → Credit Score

A prova lê os commits fixados em `ecosystem/repos.json` nos checkouts
irmãos do RiskCredit e do Credit Score. Confere o commit indicado pelo
`SOURCE_COMMIT`, sua ancestralidade e o conteúdo compartilhado. O HEAD
observado do Credit Score é registrado para evidenciar a divergência.

O publicador usa um armazenamento em memória que recebe os arquivos, o
manifesto e o ponteiro `LATEST`, nessa ordem. A verificação aplica o
schema `model_manifest.v1`, compara o conjunto exato de chaves da versão
e confere o SHA-256 de cada objeto. O hash do pacote também é conferido
contra o model card. Um subprocesso local executa o `LocalScorer` do
Credit Score fixado com os dois bundles e duas entradas sintéticas.
Os resultados individuais ficam fora do relatório. O teste exige
valores finitos no intervalo válido e diferença absoluta de até 1e-7.

## Executar

Use Python 3.10 com NumPy, pandas e XGBoost disponíveis. A prova foi
executada com NumPy 2.2.6, pandas 2.2.3 e XGBoost 3.2.0.

```powershell
py -3.10 -m cloud360.model_manifest
py -3.10 -S -m unittest discover -s cloud360/tests -v
```

O comando imprime o caminho do relatório privado. O [índice de
evidências](../../evidence/cloud360/index.json) registra seu SHA-256,
a paridade, a versão e o status da revisão.

O model card dos pins está em `PendingManualApproval`. O teste
registra a promoção como SKIP e mantém a avaliação local separada da
aprovação. A etapa cobre o adaptador em memória e o scorer local.
Transporte Floci S3 neste fluxo, assinatura de release e execução da
Lambda ficam fora desta prova.
