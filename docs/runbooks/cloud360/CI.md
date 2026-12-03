# PR-30 · CI do Cloud 360

O CI usa um ponto de entrada só, `tools/ci.py`, chamado de dois jeitos:

- **localmente**, sobre uma cópia limpa do commit, feita com `git archive` de
  HEAD: só os arquivos rastreados, sem `_private`, sem inbox e sem submódulos;
- **no GitHub Actions**, pelo workflow `.github/workflows/cloud360-ci.yml`,
  sobre o checkout do runner, com `--in-place`.

O workflow só tem permissão de leitura, não usa segredos e não faz deploy.

## Gates

| Gate | O que exige |
| --- | --- |
| `unit_suite` | Todos os `cloud360/tests/test_*.py` passam num interpretador novo |
| `references_offline` | Invariantes do registro de referências e Markdown atualizado |
| `market_matrix` | Matriz commitada igual à regenerada. Fica SKIP sem a semente privada, o que acontece sempre no GitHub |
| `integration_audit` | Nenhuma ligação quebrada entre módulos, rotas, MCP, testes e evidências |
| `compose_config` | `docker compose config` válido para todos os perfis, com placeholders nas variáveis obrigatórias |
| `requirements_cover_imports` | Todo pacote que o código importa diretamente e que a suíte carregou está fixado em `cloud360/requirements-ci.txt` |

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_ci
py -3.10 -B -m tools.ci            # cópia limpa em D:/Claude Temp/staging, apagada no fim
```

## Resultado

O código entrou no commit `8465374`, e a rodada `cloud360-pr30-ci-62e9e91f08b3`
rodou em árvore limpa: PASS.

- Suíte com 199 testes na cópia limpa. Dois foram pulados, com o motivo
  declarado:
  - a semente de capacidades não existe fora do inbox privado;
  - a evidência privada não existe no checkout.
- Os pacotes importados de fato foram cryptography, duckdb, jsonschema,
  pandas, psutil, pyarrow, scikit-learn e PyYAML, todos fixados.

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `0a2402010065` | FAIL | Três causas: o `compose config` recebeu um placeholder relativo num `*_DIR`; o `requirements-ci.txt` ainda não existia; e a cobertura comparava dependências transitivas. As três foram corrigidas |
| `62e9e91f08b3` | PASS | Árvore limpa |

## Limites

- O workflow ainda não rodou no GitHub. Isso só acontece depois de um push,
  que é decisão do dono e operação do @devops.
- Um chart Helm e um controlador GitOps de pull (Argo CD ou Flux) continuam
  pendentes.
