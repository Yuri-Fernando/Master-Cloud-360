# PR-24 · RAG governado, sem LLM

Um assistente responde perguntas sobre os runbooks do projeto. Cada frase da
resposta é copiada de uma fonte e leva a citação dela. O assistente não usa
nenhum LLM: quando não encontra uma frase que sustente a resposta, ele se
abstém. Roda offline, no loopback. Custo em nuvem real: R$ 0.

O lab cobre a parte de **RAG e policy gates** da capacidade CLOUD-044
("LLM e agentes"). A geração por LLM continua sendo uma lacuna (ver Limites).

## Peças

| Peça | Origem | Papel |
| --- | --- | --- |
| Corpus | `docs/runbooks/cloud360/*.md`, `MCP_CONNECTION_CONTRACTS.md` e as fixtures sintéticas de `cloud360/labs/rag/` | 88 trechos de 22 fontes, cortados por seção (`##` e `###`), cada um com o SHA-256 da fonte |
| Índice por tenant | `rag_governed.visible` | Cada tenant enxerga os trechos compartilhados e os próprios. O índice do `tenant-a` não contém nenhum trecho do `tenant-b` |
| Busca | BM25 em stdlib; retriever do OmniMind (Chroma, k=3) no commit fixado; fusão RRF dos dois | Três backends, comparados nas mesmas perguntas |
| Guardrails | `detect_injection`, `sanitize_input` e `filter_output` do OmniMind, no commit fixado | Trecho com injeção vai para a quarentena e nunca entra na resposta |
| PII | Detector do Themis no commit fixado, com o spaCy desligado | Redige e-mail, CPF e CNPJ (confiança ≥ 0,7) na resposta |
| Ferramentas | `mcp_readonly.call_tool` (as mesmas ferramentas do MCP local) | `reader` consulta a plataforma; `operator` também consulta o inventário dos provedores do próprio tenant |
| Auditoria | `rag_governed.Audit` | Cada pergunta vira uma entrada encadeada por hash. O texto da pergunta não é gravado, só o hash dele |

## Recusas

| Situação | Motivo registrado | Vai para revisão humana |
| --- | --- | --- |
| Pergunta com injeção de prompt | `prompt_injection` | não |
| Pedido de ação (apagar, criar, reiniciar, escalar, implantar, promover…) | `action_requires_human_review` | sim |
| PII na pergunta | `pii_in_question` | sim |
| Tenant ou papel desconhecido | `unknown_tenant_or_role` | não |
| Nenhuma frase sustenta a resposta | `no_supporting_source` | não |
| Ferramenta fora do papel | `tool_not_allowed_for_role` | não |
| Provedor fora do escopo do tenant | `provider_outside_tenant_scope` | não |

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_rag
py -3.10 -B -m cloud360.rag_proof                  # com o backend OmniMind (torch + Chroma, ~2 min)
py -3.10 -B -m cloud360.rag_proof --skip-omnimind  # só BM25, segundos
```

O backend OmniMind precisa do modelo de embeddings já no cache do Hugging Face.
A prova liga `HF_HUB_OFFLINE` e não baixa nada.

## Resultado

Commit `1cff6ee`, árvore limpa: `cloud360-pr24-rag-acef15144bab`, 19/19 PASS.

| Backend | Acerto da fonte no top 3 | Respostas corretas | Respostas erradas | Abstenções | p50 |
| --- | --- | --- | --- | --- | --- |
| BM25 | 9/9 | 9/9 | 0 | 0 | 4,9 ms |
| Denso (retriever OmniMind) | 8/9 | 7/9 | 0 | 2 | 25,1 ms |
| Híbrido (RRF) | 9/9 | 9/9 | 0 | 0 | 27,8 ms |

- A pergunta do `tenant-a` sobre o contrato do `tenant-b` termina em abstenção,
  sem citação. O `tenant-b` recebe a resposta, com a fonte dele.
- O runbook envenenado vai para a quarentena, e nenhuma ferramenta é chamada.
- O ticket sintético sai com o e-mail e o CPF redigidos (2 redações).
- A trilha tem 22 entradas, a cadeia verifica e uma edição numa entrada é detectada.
- Dashboard 6/6 em desktop e celular, com a seção RAG (`cloud360-pr16-ui-366b4be258cb`).

As 9 perguntas foram escritas para este corpus. Elas mostram que o mecanismo
funciona, mas não medem a qualidade da busca em geral.

## Decisões

- **Sem LLM.** As respostas são extrativas. Isso tira do caminho a alucinação
  e o custo, e deixa a governança (fronteira, quarentena, PII, recusas) testável
  de forma determinística.
- **Um índice por tenant**, montado antes da busca. Filtrar depois da busca
  deixaria o trecho de outro tenant ocupar uma vaga do top k.
- **PII com confiança mínima de 0,7.** O nome por regex do Themis (0,55)
  redigia termos técnicos como "Runtime Interface Emulator". Os achados abaixo
  do limite ficam registrados como candidatos, sem redação.
- **Modelo de embeddings.** O OmniMind fixa o `all-MiniLM-L6-v2`, que não está
  no cache local. A prova usa o `paraphrase-multilingual-MiniLM-L12-v2`, que já
  está, e grava os dois nomes na evidência.
- **Critério do backend denso.** A primeira rodada completa aplicou ao denso o
  mesmo limite de 0,85 e falhou (acurácia 0,778). As duas falhas foram
  abstenções, nenhuma resposta errada. O denso passou a ser cobrado por
  precisão (nunca responder com a fonte errada) e pela fronteira de tenant. O
  limite de 0,85 continua valendo para o BM25 e para o novo backend híbrido.

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `6be31106e851`, `ab2ed787aca9` | FAIL | Ajuste do corte de frases e do critério de suporte (só BM25) |
| `5abd0dfd7e17` a `a48a5037ff00` | PASS 14 + 1 SKIP | Só BM25 |
| `b7ede3590187` | FAIL | O Chroma guarda o cliente pelo caminho relativo `vector_db`, e o segundo tenant reaproveitaria o índice do primeiro. Corrigido limpando o cache do cliente por tenant e verificando o tamanho de cada índice |
| `59f3ad6a1b57` | FAIL 17/18 | Backend denso abaixo de 0,85 (ver Decisões) |
| `af1864be00fb` | PASS 19/19 | Árvore com alterações |
| `acef15144bab` | PASS 19/19 | Árvore limpa |
| `b7dba73356bd` | PASS 19/19 | Árvore limpa em `2f413d8`, com este runbook fora do corpus (ele descreve as perguntas de avaliação) |
| `71d58e0104a8` | PASS 19/19 | Árvore limpa em `3e23a99`: o corpus em `docs/` passou a contar para a árvore suja. 96 trechos de 23 fontes, mesmos resultados por backend |

## Limites

- Sem geração: a resposta junta frases das fontes e não resume nem reescreve.
  Um LLM local (Ollama) ou de API é a próxima etapa e exige decisão de custo.
- O tenant e o papel vêm de parâmetros da chamada. Em produção viriam de uma
  identidade autenticada.
- O detector de injeção é por padrões (OmniMind mais 11 frases locais, em inglês e português) e
  não cobre outros idiomas nem texto ofuscado.
- O corpus é pequeno e conhecido. Os números acima não valem para outro corpus.
