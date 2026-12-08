# Estudo de recuperação do RAG (REAUDITORIA §6)

Execução `cloud360-rag-study-482bd898e7f3` · PASS · commit `4f52573` (árvore com alterações) · 2026-12-08T18:09:39+00:00

Gerado por `py -3.10 -B -m cloud360.rag_retrieval_study`. Offline, sem LLM, com o `create_retriever` fixado do OmniMind (`c3e0d0a`, Chroma, k=3) e o modelo `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.

## Causa raiz

O modelo lê no máximo 128 tokens. 112 de 158 chunks passam disso (mediana 201, máximo 866): o backend só vetorial indexa o começo de cada seção e não enxerga o resto. O trecho novo de FINOPS.md (commit 0240ed3) cai no começo de uma seção, enquanto a resposta de SERVERLESS_LAB_A.md fica além do corte; a falha é um sintoma desse limite, não da pergunta.

## Variantes (todas só vetoriais)

| Variante | Documentos indexados (tenant-a) | Portão de precisão | Respostas erradas | hit@3 grounded | hit@3 independentes | hit@3 itens conhecidos | Híbrido: grounded / independentes / itens |
|---|---|---|---|---|---|---|---|
| `baseline` | 157 | FAIL | ['lambda_runtime'] | 0.8889 | 0.8 | 0.4808 | 1.0 / 0.9333 / 1.0 |
| `normalized` | 157 | FAIL | ['latency_alerts', 'lambda_runtime'] | 0.7778 | 0.9333 | 0.5481 | 1.0 / 1.0 / 0.9904 |
| `contextual` | 157 | PASS | - | 1.0 | 0.9333 | 0.4519 | 1.0 / 0.9333 / 1.0 |
| `windows` | 970 | PASS | - | 0.8889 | 0.8667 | 0.7885 | 1.0 / 0.9333 / 0.9904 |
| `windows_norm` | 970 | PASS | - | 0.8889 | 0.8667 | 0.7692 | 1.0 / 0.9333 / 1.0 |

BM25 sozinho: grounded 1.0, independentes 1.0, itens conhecidos 1.0 (104 itens).

## Decisão

Base passa no portão: False. Qualificadas (passam no portão inalterado e não reduzem nenhum conjunto, vetorial ou híbrido): ['windows_norm']. Escolhida: `windows_norm`.
- `normalized` rejeitada: falha no portão de precisão; vector/grounded: hit@3 0.7778 < 0.8889; hybrid/known_items: hit@3 0.9904 < 1.0
- `contextual` rejeitada: vector/known_items: hit@3 0.4519 < 0.4808
- `windows` rejeitada: hybrid/known_items: hit@3 0.9904 < 1.0

## Perdas por variante

- `baseline`: vetorial {grounded: ['lambda_runtime'], independentes: ['k8s_bind', 'oracle_admin', 'oomkilled'], itens conhecidos: 54}
- `normalized`: vetorial {grounded: ['latency_alerts', 'lambda_runtime'], independentes: ['k8s_bind'], itens conhecidos: 47}
- `contextual`: vetorial {grounded: [], independentes: ['k8s_bind'], itens conhecidos: 57}
- `windows`: vetorial {grounded: ['latency_alerts'], independentes: ['k8s_bind', 'oomkilled'], itens conhecidos: 22}
- `windows_norm`: vetorial {grounded: ['latency_alerts'], independentes: ['k8s_bind', 'oomkilled'], itens conhecidos: 24}
