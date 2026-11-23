# Conflitos e decisões de contexto

## Reconciliação do handoff de 23/11/2026

`00_INBOX_REFERENCIAS/` e `handoff/inbox/` não existem neste checkout. Os 17
caminhos declarados foram comparados com hashes medidos na raiz, no material
histórico local e nos ZIPs disponíveis.

| Resultado | Itens declarados |
| --- | --- |
| Cópias idênticas | Blueprint Argus e handoff de 05/11, ambos com SHA esperado |
| Cópias idênticas | Plano Cloud 360, seed de serviços v1, policy seed, leitura inicial e ZIP de planejamento |
| Cópias idênticas | ZIP de vagas, adendo de vagas, matriz de capacidades e leitura inicial do pacote de vagas |
| MISSING | `Markdown colado.md`, cujo SHA difere do README atual |
| MISSING | `MASTER_CLOUD_360_ATUALIZACAO_LEIA_PRIMEIRO_2026-11-23.txt` |
| MISSING | Pesquisa de vagas/serviços em `.md` e `.txt`, declaradas idênticas entre si |
| MISSING | Catálogo v2 de vagas/Floci e ZIP de adendo da pesquisa |

São seis entradas ausentes, cinco hashes distintos. O índice privado guarda
os hashes declarados, as origens verificadas e todos os membros presentes.

## Prioridade e resolução

| Divergência | Decisão F0 |
| --- | --- |
| Plano mais antigo sugere MCP read-only cedo, antes de jornadas autorais | Aplicar a ordem pedida pelo usuário. Clones MCP são referências em disco até sua fase. |
| Megaprompt usa F1 para baseline na lista inicial e F1/PR-02 para Compose na sequência de PRs | Usar PR-00/01 para contexto, auditoria e Jarvis. A próxima etapa é PR-02 para Floci Azure, condicionada à verificação local da baseline. |
| Seed v1 disponível e v2 citado como canônico | Preservar v1 como insumo histórico. Aguardar o v2 para a carga prevista. Nenhuma entrada recebe status de execução com base no catálogo. |
| Matriz de 62 capacidades e seed de 232 serviços com 58 grupos | Tratar como entidades diferentes e criar relações explícitas na fase de catálogo. |
| Plano sugere QuickSight metadata de versões posteriores, baseline usa 2.4.0 | Preservar o pin, registrar cobertura como declaração de upstream até teste. |
| README alterna 13/13 e 18/18 em blocos AWS real e contém pendências antigas de ArgoCD | Separar sessões datadas na auditoria e preservar o histórico. |
| Handoff inclui exemplos de AWS real, MCP, curso e comandos externos | Usar como evidência documental. A ordem e a autorização vêm do pedido do usuário. |
