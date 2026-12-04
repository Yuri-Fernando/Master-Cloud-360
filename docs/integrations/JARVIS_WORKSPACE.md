# Workspace Jarvis para Cloud 360

O diretório ignorado `_private/cloud360/jarvis-workspace/` é o workspace
de contingência. Seu registro `registry/REPOS.json` guarda origem, SHA de pin
e do HEAD, licença identificada no commit, caminho local e finalidade.
A busca pelos diretórios conhecidos e por `JARVIS_ROOT` ficou sem uma
instalação privada identificável. Estado `PENDING_PRIVATE_JARVIS_INTEGRATION`.

**Atualização 03/12/2026.** A instalação real do JARVIS foi localizada pelo
`repository_pool` do control plane, com 212 repositórios e cards gerados por
`jarvis.py refresh`. O pool já contém `floci` em outro commit
(`f4c8237`) além da cópia de contingência (`0dd02ae`). O Cloud 360 passa a
consultar o pool por referência, e `tools/storage_manager.py plan-clone`
responde `REUSE` quando a origem já existe. Nenhum clone foi movido ou apagado.
A consolidação das duplicatas (`floci`, três `agent-skills-*`, duas cópias de
skills da Trail of Bits) depende de autorização do dono. Estado:
`JARVIS_POOL_LINKED_BY_REFERENCE`.

**Atualização 04/12/2026.** O dono autorizou a consolidação. Os clones de
referência agora vivem só no pool do Jarvis (`repository_pool` de
`~/.claude/config/jarvis.json`, padrão `F:/Jarvis/repos`). O workspace privado
guarda só o índice (`registry/REPOS.json`). `tools/jarvis_workspace.py sync
--apply` clona e inspeciona apenas no pool e recusa um pool que seja link.
As 11 referências foram consolidadas, a checagem de duplicatas voltou vazia e
`jarvis.py refresh` reindexou o pool. O `floci` do pool foi avançado por
fast-forward até o pin `0dd02aed44fa`. Estado: `JARVIS_POOL_ONLY`.

```powershell
py -3.10 tools/jarvis_workspace.py doctor
py -3.10 tools/jarvis_workspace.py sync
py -3.10 tools/jarvis_workspace.py sync --apply floci floci-az floci-gcp
py -3.10 tools/jarvis_workspace.py audit
py -3.10 tools/jarvis_workspace.py status
py -3.10 tools/jarvis_workspace.py pin floci-az SHA_COMPLETO
```

No Linux use `python3`. `sync` e `pin` exigem `--apply` para gravar,
e o pin seleciona um commit já disponível no clone. `sync` reutiliza os
clones existentes sem fetch nem reset. As origens públicas estão em
allowlist e o clone inicial é raso, anônimo, sem checkout e sem submódulos.
Use `git ls-tree HEAD` ou `git show HEAD:README.md` no clone para consultar
arquivos. A identificação automática da licença é uma triagem para leitura.

Para reconciliar com um Jarvis privado confirmado, configure previamente
o ignore de `workspaces/cloud360/` no Jarvis. Execute
`jarvis_workspace.py --jarvis-root CAMINHO doctor` e faça o dry-run de
`sync` nesse destino. Preserve os pins registrados e compare o resultado
antes de mover cópias ou atualizar referências. O Jarvis público de
documentação é rejeitado como destino.

Os projetos autorais foram indexados por referência aos checkouts e pins do
manifesto existente. CreditScore apresentou drift. IA Agentica e o índice
de projetos pessoais ficaram somente como referências. Os MCPs clonados
são referências com execução desabilitada no registro.


**Atualização 03/12/2026 (F1).** As 86 referências do megaprompt estão em
[CLOUD360_REFERENCES.md](CLOUD360_REFERENCES.md), geradas por
`tools/references.py` a partir de `ecosystem/references.json`. Cada uma traz:

- licença;
- classe de risco;
- módulos consumidores;
- presença no pool;
- decisão de clone.

Nenhum clone novo foi feito. O lab usa 12 delas por imagem ou pacote com
versão fixada, e 9 já estão no pool do JARVIS. O GitHub classifica a licença
do `aws-emulator`, antes marcado como MANUAL_REVIEW, como CC0-1.0.

## Referências registradas em 23/11/2026

| Repositório | SHA | Licença | Estado |
| --- | --- | --- | --- |
| `floci` | `0dd02aed44fac1f5c1f77c85deea9e182aa9ada6` | MIT | AVAILABLE |
| `floci-az` | `9d66d0eef66cd264c2497c392f2edf84217c823f` | MIT | AVAILABLE |
| `floci-gcp` | `1f4b965fe9283db8cf62c30aca59146a3b09f2a2` | MIT | AVAILABLE |
| `floci-oci` | `a3b8eff69cd5f06a509a2f4b1081fe2cd03e4da1` | MIT | AVAILABLE |
| `floci-ui` | `ef2416ffb09d78a0c48a2cfa6ab25b01947be4ca` | MIT | AVAILABLE |
| `floci-cli` | `2b721ae1fa4774d3783b1c444a6e77f8c9620587` | MIT | AVAILABLE |
| `floci-mcp-unofficial` | `5564c1d3a8690f017da22833d308e425fba4cc00` | MIT | AVAILABLE |
| `steampipe-mcp` | `ce24349a01dcb3e47080ed5c434fa29c5888b009` | Apache-2.0 | AVAILABLE |
| `aws-emulator` | `84da19bd67028ad764edcb1ea807415f79cd5908` | MANUAL_REVIEW | AVAILABLE · parcial |
| `dvn-workshop-maio` | `6626aa97d1230a684176486c79427113dbbb6da0` | UNDECLARED | AVAILABLE |
| `eks-express-iac` | `e39b7ab215149d9014f958f5bf22f7247156c725` | UNDECLARED | AVAILABLE |

A tentativa com checkout no volume G: falhou. Os clones foram recuperados
sem materializar as árvores de trabalho. O download raso completo do
emulador AWS excedeu o timeout e o clone parcial foi usado para a referência.
Os dois repositórios de curso não apresentaram arquivo de licença
reconhecido na raiz. Permanecem como referências de leitura local.
