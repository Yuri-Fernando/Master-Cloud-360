# PR-10 · Decisão de governança Themis

A prova usa o detector de PII, o motor, a configuração de políticas e o
logger do Themis no commit fixado em `ecosystem/repos.json`. O runner
lê os bytes originais com `git cat-file`, verifica os cinco blobs e prepara
uma cópia temporária com esses arquivos.
O teste seleciona a detecção determinística e roda com fixtures sintéticos.

O contrato `governance_decision.v1` leva versão, decisão, nível de risco,
IDs de política e contagem de achados. O adaptador registra esses
metadados antes de encaminhar. Só uma decisão `allow` com zero achados
segue para o consumidor sintético. Uma falha de validação ou gravação
impede o encaminhamento.

| Cenário sintético | Decisão | Encaminhamento |
| --- | --- | --- |
| Texto não pessoal | `allow` | Sim |
| E-mail de teste | `requires_human_review` | Retido |
| Biometria em decisão automatizada | `deny` | Retido |
| Caso de saúde pendente de revisão | `requires_human_review` | Retido |
| Caso de saúde com decisão sujeita a mitigação | `allow_with_mitigation` | Retido |

## Executar

Use Python 3.10 com Pydantic e PyYAML e mantenha disponível o checkout
irmão do Themis com o commit fixado.

```powershell
py -3.10 -m cloud360.themis_proof
py -3.10 -S -m unittest discover -s cloud360/tests
```

O relatório e a auditoria ficam no diretório privado que o runner imprime.
O [índice de evidências](../../evidence/cloud360/index.json) guarda os
hashes dos dois arquivos. A prova usa um consumidor sintético em processo.
A execução do OmniMind, do LLM e do MCP ficou SKIP nesta etapa. As decisões
são resultados da configuração do laboratório em cenários sintéticos.
