# Vitrine pública na VPS Oracle

A vitrine é a única parte do Cloud 360 que fica no ar o tempo todo. Ela mostra o mesmo painel do laboratório,
somente leitura, numa VPS Oracle Always Free. Custo: R$ 0.

| Item | Valor |
|---|---|
| Máquina | VM.Standard.A1.Flex (ARM64), 2 OCPU, 12 GB, Ubuntu 24.04, `sa-saopaulo-1`, Always Free |
| Endereço público | `https://<máquina>.<tailnet>.ts.net:8443/` (Tailscale Funnel, certificado válido, sem domínio próprio) |
| Contêiner | `cloud360-showcase`, projeto Compose `cloud360` em `/home/ubuntu/cloud360` |
| Código | [`cloud360/showcase.py`](../../../cloud360/showcase.py), [`deploy/oracle/`](../../../deploy/oracle/), [`tools/oracle_showcase.py`](../../../tools/oracle_showcase.py) |
| Testes | [`test_showcase.py`](../../../cloud360/tests/test_showcase.py) (12) |
| Evidência | chave `oracle_showcase_2026_12_08` do [índice](../../evidence/cloud360/index.json) |

## Arquitetura

```mermaid
flowchart LR
  V[Visitante] -- HTTPS :8443 --> F[Tailscale Funnel]
  F -- 127.0.0.1:8780 --> C["cloud360-showcase<br/>read-only, usuário 65534,<br/>256 MB, 0,5 CPU"]
  C -- lê --> S[(snapshot revisado<br/>dentro da imagem)]
  subgraph infra-observability [Rede e stack já existentes na VPS]
    P[Prometheus] -- scrape /metrics --> C
    A[Alloy] -- logs do Docker --> L[Loki]
    P --> AM[Alertmanager]
    G[Grafana] --> P
    G --> L
  end
  D[Dono, pelo Tailscale] -. SSH .-> VPS[(deploy.sh / rollback.sh)]
```

O que entra na imagem é só o necessário para servir a página:

- **O fecho de imports do servidor**, calculado importando `cloud360.showcase` num interpretador limpo. O bundle
  recusa qualquer arquivo de deploy, prova, captura, IaC, serverless ou teste. Os kits de provisionamento não
  existem na VPS.
- **A página** (`cloud360/web`) e as contas sem IDs ([`cloud_accounts.showcase.json`](../../../cloud360/cloud_accounts.showcase.json)).
- **O snapshot**: a resposta de cada rota da API, exportada na máquina do dono. Antes de ser gravado, o snapshot
  é varrido em busca de chaves, tokens, e-mails, números de conta de 12 dígitos, GUIDs sem máscara e caminhos
  locais. Se algo aparece, a exportação falha. O relatório de discos da estação do dono fica fora da vitrine.

A única informação ao vivo é o cartão da Oracle. O próprio processo que serve a página o grava ao iniciar,
no mesmo contrato das provas de deploy, com expiração `permanente`. Se a página responde, a Oracle está no ar.

## O que o painel diz de cada coisa

O painel classifica cada item numa destas seis categorias ([`clouds.py`](../../../cloud360/clouds.py)):

| Classificação | Quando |
|---|---|
| Infraestrutura real ativa | Recurso real com status no ar. Hoje só a Oracle. |
| Nuvem real desligada após validação | AWS, Google Cloud e Azure: subiram em 08/12/2026, passaram na prova e foram destruídas com verificação. |
| Evidência histórica de execução real | A prova mais recente de cada nuvem real. Não é recurso ativo. |
| Emulado | Floci ou contêiner local no ar. Na VPS, nenhum. |
| Simulado | Dados sintéticos do laboratório, como a atividade de clientes da camada Gold e os eventos de AIOps, caos e carga. |
| Sob demanda | Desligado. Sobe com um comando do dono, na máquina dele. |

Uma pilha desligada ou emulada nunca é classificada como real ativa. Um teste garante isso.

## Segurança

- **Visitantes não alteram nada.** O servidor só responde a GET e HEAD. POST, PUT, PATCH, DELETE e OPTIONS
  recebem 405, e não existe rota de administração.
- **Host fixo.** Só os Host headers listados em `CLOUD360_ALLOWED_HOSTS` são aceitos. Qualquer outro recebe 403.
- **Cabeçalhos.** CSP sem inline, HSTS, `X-Frame-Options: DENY`, `nosniff`, `no-referrer` e Permissions-Policy.
- **Contêiner endurecido.** Sistema de arquivos read-only, usuário 65534, `cap_drop: ALL`, `no-new-privileges`,
  64 pids, 256 MB, 0,5 CPU. A porta é publicada só em `127.0.0.1:8780`.
- **Logs sem IP nem cabeçalhos.** Cada linha traz só método, status e rota.
- **Administração só pela rede privada.** O deploy roda por SSH no endereço do Tailscale. A chave privada é
  passada ao `ssh` como caminho e nunca é lida nem copiada. Os endereços e o nome da máquina ficam em
  `_private/cloud360/oracle.json`, fora do git.
- **O que não foi tocado:** os 16 contêineres existentes, a Security List da OCI, o UFW, o rpcbind (porta 111),
  as portas 8000, 6001 e 6002 do Coolify, o `tailscale serve` da porta 443 e a stack de observabilidade, que não
  foi reinstalada.

**Achado reportado, não alterado:** o Coolify publica 8000, 6001 e 6002 em `0.0.0.0`. As regras de portas
publicadas pelo Docker passam por cima do UFW, então a Security List da OCI é a única barreira. A verificação
confirma de fora que as quatro portas estão fechadas no IP público.

## Observabilidade

Nada foi reinstalado. Integração na stack existente:

| Peça | Mudança | Arquivo no repo |
|---|---|---|
| Prometheus | Job `cloud360` acrescentado ao `prometheus.yml`, validado com `promtool` e aplicado com `/-/reload`, sem reiniciar. Backup antes de cada execução. | [`prometheus-job.yml`](../../../deploy/oracle/observability/prometheus-job.yml) |
| Regras | Arquivo novo `rules/cloud360.yml` com `Cloud360ShowcaseDown` (5 min) e `Cloud360Http5xx` (10 min) | [`cloud360-rules.yml`](../../../deploy/oracle/observability/cloud360-rules.yml) |
| Grafana | Dashboard novo "Cloud 360 · vitrine pública": up, requisições por rota e por classe, latência p95, memória, CPU e logs | [`cloud360-showcase.json`](../../../deploy/oracle/observability/cloud360-showcase.json) |
| Loki | Nenhuma: o Alloy já coleta os logs de todos os contêineres. O contêiner aparece como `container="cloud360-showcase"`. | — |

## AIOps sobre a VPS real (somente leitura)

O mesmo motor de AIOps avaliado nos cenários sintéticos lê as métricas reais da VPS. Código em
[`cloud360/aiops/vps_watch.py`](../../../cloud360/aiops/vps_watch.py). Testes em
[`test_reaudit.py`](../../../cloud360/tests/test_reaudit.py). Evidência na chave `aiops_vps_2026_12_08` do índice.

- **Acesso.** Um túnel SSH pelo Tailscale (`127.0.0.1:29090` → Prometheus da VPS em `127.0.0.1:9090`). Ele fecha no
  fim da execução. Nada é instalado na VPS.
- **O que roda.** Detectores estático, EWMA e MAD nos sinais da vitrine (queda, erros, p95) e do host (CPU, memória,
  disco, carga). Previsão de disco e memória. RCA na topologia Funnel → vitrine → host.
- **O que não roda.** Nenhuma ação. A remediação fica em `recommend_only`, e todo alvo na VPS sai como
  `blocked_by_policy`.
- **Regra aprendida com dado real.** No primeiro simulado, EWMA e MAD acusaram o disco plano em 26 %, e o RCA culpou
  o host. Agora um sinal de saturação só conta como anomalia estatística com o valor em pelo menos 50 % do limite.

| Execução | Resultado |
|---|---|
| `cloud360-aiops-vps-6bb6e8413de4` (observação de 6 h) | PASS: nenhum incidente; CPU 28 %, memória 27 %, disco 26 %, p95 4,7 ms |
| `cloud360-aiops-vps-drill-f92f9fb5db5c` (simulado de queda) | FAIL: detectou em 42,6 s, mas o RCA apontou o host (falso positivo do disco). Ficou registrado. |
| `cloud360-aiops-vps-replay-4c3c9132d8e0` | PASS: a mesma janela, reavaliada com a correção, aponta a vitrine |
| `cloud360-aiops-vps-drill-0638d2213f2f` (segundo simulado) | PASS: Prometheus viu em 41,9 s, AIOps em 43,1 s, alerta real disparou em 330 s, fora do ar por 331 s, alerta resolvido |
| `cloud360-aiops-vps-replay-ab9c5188d56c` | PASS: vitrine em primeiro, sem falso positivo de recurso, nenhuma ação |
| `cloud360-aiops-vps-ccf0f39f651f` (observação depois dos simulados) | PASS: nenhum sinal anômalo |

```bash
py -3.10 -B -m cloud360.aiops.vps_watch                 # observação somente leitura
py -3.10 -B -m cloud360.aiops.vps_watch --drill         # para só o cloud360-showcase, mede e religa
py -3.10 -B -m cloud360.aiops.vps_watch --replay <id>   # reavalia um simulado com as séries guardadas
```

O simulado derruba a vitrine por cerca de 5 minutos, de propósito, para o alerta `Cloud360ShowcaseDown`
(`for: 5m`) disparar de verdade. Nenhum outro contêiner é tocado.

## Operação

```bash
# Na máquina do dono, com o Tailscale conectado
py -3.10 -B -m tools.oracle_showcase deploy   # exporta, empacota, envia, roda deploy.sh, liga o Funnel e verifica
py -3.10 -B -m tools.oracle_showcase verify   # 26 checks funcionais e de segurança, com evidência
py -3.10 -B -m tools.oracle_showcase backup   # puxa config e backups para a pasta externa sincronizada com o Google Drive
```

- **Reprodutível.** Tudo o que roda na VPS sai do repo: Dockerfile com a base `python:3.10-slim` fixada por digest
  e resolvida para arm64, compose, scripts e arquivos de observabilidade. O `deploy.sh` é idempotente.
- **Versionado.** A imagem recebe a tag com os 12 primeiros caracteres do SHA do commit, e a faixa do topo da
  página mostra essa versão.
- **Backup externo.** O comando `backup` grava `cloud360-oracle-<data>.tar.gz` e o `.sha256` numa pasta fora do repo
  e fora da VPS, sincronizada com o Google Drive. Nada é apagado: cada execução cria um arquivo novo.
- **Rollback.** Na VPS, `/home/ubuntu/cloud360/rollback.sh` derruba só o `cloud360-showcase`, restaura o
  `prometheus.yml` original (o backup do primeiro deploy), move as regras e o dashboard para `backups/rolled-back/`,
  recarrega o Prometheus e fecha o Funnel.

## Provas de 08/12/2026

| Execução | Resultado |
|---|---|
| `cloud360-oracle-deploy-956c98a35b5e` | PASS 5/5: snapshot sem vazamentos, bundle, upload, `deploy.sh`, Funnel |
| `cloud360-oracle-verify-f88e07a4b8b5` | FAIL 25/26: o Loki ainda não tinha recebido a primeira linha. Ficou registrada. |
| `cloud360-oracle-verify-0bfb5c8e7a7e` | PASS 26/26: 105 linhas no Loki |
| `cloud360-oracle-backup-387414e804f9` | PASS 4/4: 41 entradas, nenhuma chave, hash conferido |
| `cloud360-oracle-deploy-b71c9127fe3e` e `…-verify-54ba3e91b07c` | PASS 5/5 e 26/26 depois do ajuste da última prova da Oracle |
| `cloud360-oracle-deploy-980e5a61f646`, `…-verify-4cb4cea2e588` e `…-backup-2ccc8db2d3dd` | PASS 5/5, 26/26 e 4/4: versão no ar `8c371be` |
| `cloud360-oracle-deploy-e0b3a0aa6a46`, `…-verify-3b66c95d9f03` e `…-backup-cd3f480c1efe` | PASS 5/5, 26/26 e 4/4 depois da reauditoria: versão no ar `99d199b`, com o AIOps real e o nível de prova do catálogo |

![Seção Nuvens na vitrine pública da Oracle](../../evidence/cloud360/oracle/oracle-showcase-nuvens-desktop.png)

![AIOps sobre a VPS real na vitrine](../../evidence/cloud360/oracle/oracle-showcase-aiops-desktop.png)

![Catálogo com nível de prova por serviço](../../evidence/cloud360/oracle/oracle-showcase-catalogo-desktop.png)
