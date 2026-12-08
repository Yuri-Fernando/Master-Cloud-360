# REAUDITORIA: comparativo final com a baseline `99d199b`

**Data:** 2026-12-08
**Branch:** `feat/cloud360-pr15-platform-core`
**Gasto em nuvem real:** R$ 0
**Registro no índice:** `reaudit_final_2026_12_08` (baseline: `reaudit_2026_12_08`)

Todos os números saem de artefatos com SHA-256 conferido em `_private/cloud360/evidence/`:

- auditoria de capacidades `cloud360-capability-audit-efee1e6eb316`;
- rodada completa `cloud360-reproof-76b5459eaea7`;
- reexecuções isoladas `bd57d7a0b55c` e `226e4560a900`.

A coluna "Final" segue as mesmas regras da coluna da baseline.

## Errata (2026-12-08, depois de `b8387d0`)

Três afirmações da versão de `b8387d0` estavam erradas e foram corrigidas na tabela abaixo:

1. **Módulo novo.** O 47º módulo atribuído ao `lab_runtime` é, na verdade, `provider_multicloud_sweep`, que entrou em
   `36af71d`. O `lab_runtime` já existia entre os 46 da baseline e foi conferido no `platform_modules.json` de
   `99d199b`. Os 47 IDs são únicos.
2. **Provas da baseline depois das reexecuções.** O número é 23/24, não 24/24. A entrada `reaudit_2026_12_08`
   registra o `rag_proof` ainda em FAIL depois das reexecuções; a regressão só foi resolvida em `01a14db`.
3. **Testes com `-S`.** A suíte `cloud360/tests` depende de pacotes de terceiros instalados no Python 3.10 canônico
   (boto3, PyYAML, cryptography, scikit-learn e outros). O `-S` desliga o `site-packages`, então os 12 erros de
   importação eram do comando, não dos testes. O comando correto é
   `py -3.10 -B -m unittest discover -s cloud360/tests`, sem `-S`; `tools/tests` passa com e sem `-S`. O roteiro de
   retomada foi corrigido.

## Veredito

**PASS_WITH_FINDINGS.** Integração: `INTEGRATED_WITH_GAPS` (1 lacuna aberta, ver abaixo). Este documento não força
PASS.

## Números

| Métrica | Baseline `99d199b` | Final | Observação |
|---|---|---|---|
| Módulos da plataforma | 46 | 47 | novo `provider_multicloud_sweep` (`36af71d`); ver errata |
| Testes (`cloud360/tests`) | 279 OK | 354 OK, 5 skipped | `tools/tests`: 10 OK. Com `-S`, 12 testes falham ao importar pacotes de terceiros (boto3/botocore, yaml). Não é falha de lógica. |
| Artefatos de evidência verificados | 297 | 342 | 0 divergências de SHA-256; 80,3 MB em `_private/cloud360/evidence` |
| Provas na rodada completa | 23/24 | 28/30 | ver "Rodada completa" |
| Provas depois das reexecuções isoladas | 23/24 | 30/30 | as duas falhas passaram sem mudança de código; ver errata |
| Serviços com prova no catálogo (232) | 77 com prova, 155 sem | 161 com prova, 71 sem | só conta PASS com SHA-256 |
| Integrações quebradas | 0 | 0 | |
| Órfãos | 0 | 0 | |
| Lacunas de integração | 26 sem motivo registrado | 1 aberta, 24 justificadas, 0 vencidas | `JUSTIFIED` nunca conta como PASS |
| Regressões abertas | 1 (RAG só vetorial) | 0 | corrigida em `01a14db` |
| Segredos encontrados | 0 | 0 | arquivos sensíveis rastreados: 0; lacunas no `.gitignore`: 0 |

### Catálogo por nível de prova

| Nível | Total | AWS | Azure | GCP | OCI |
|---|---|---|---|---|---|
| `REAL_ACTIVE` | 1 | 0 | 0 | 0 | 1 |
| `REAL_VALIDATED` | 8 | 4 | 2 | 2 | 0 |
| `DATA_PLANE_VERIFIED_LOCAL` | 43 | 13 | 9 | 10 | 11 |
| `EMULATOR_CONTROL_PLANE` | 56 | 25 | 12 | 9 | 10 |
| `PATTERN_OSS_LOCAL` | 53 | 9 | 15 | 15 | 14 |
| `NOT_VERIFIED` | 71 | 7 | 20 | 22 | 22 |

`PATTERN_OSS_LOCAL` é equivalente open source rodando localmente. Não é serviço nativo comprovado.

### Classes dos módulos

| Classe | Módulos |
|---|---|
| Simulado | 18 |
| Sob demanda | 14 |
| Emulado | 8 |
| Ativo real | 3 |
| Desligado após validação | 2 |
| Evidência histórica | 2 |

Origem dos dados: 6 módulos com dados reais, 20 com sintéticos e 21 sem dados.

## Rodada completa

`py -3.10 -B -m tools.reproof_all` (rodada `cloud360-reproof-76b5459eaea7`): **28/30 PASS**.

| Prova | Rodada completa | Reexecução isolada | Causa |
|---|---|---|---|
| `aws_deploy_floci` | FAIL (`5ee747d692f0`) | PASS 13/13 (`bd57d7a0b55c`) | `compose up` falhou com o host disputado |
| `observability_proof` | FAIL (`f60186017e2d`, 21 checks PASS antes do erro) | PASS 24/24 (`226e4560a900`) | `RemoteDisconnected` sob contenção de carga; teardown verificado |

As duas rodadas com falha ficam no índice, em `failed_then_fixed`. Nenhum teste foi alterado.

Durante a rodada, com autorização do usuário, foram parados dois containers fora do laboratório: `floci` e
`floci-aws-eks-argus-platform-lab-eks`. Eles não foram removidos.

As 6 provas novas entraram na rodada e passaram:

- `market_matrix_build`;
- `aiops_study`;
- `rag_retrieval_study`;
- `oracle_restore`;
- `supply_chain`;
- `dashboard_ui_proof` (com as novas visões).

## Novas capacidades efetivamente provadas

| Capacidade | Prova | Commit |
|---|---|---|
| Catálogo v2 canônico (232 serviços), reconciliado com o v1, com nível de prova por serviço contando só PASS com SHA-256 | catálogo `CANONICAL` | `36af71d` |
| Varredura Floci multicloud por operação; limites do emulador ficam `UNSUPPORTED`, com motivo | `floci_sweep_2026_12_08` | `36af71d` |
| Estudo experimental do AIOps e regra da VPS com piso de efeito | `aiops_study_2026_12_08` | `4f52573` |
| Correção do RAG só vetorial com indexação em janelas, escolhida por regra pré-registrada | `rag_study_2026_12_08`, pr24 `80e1df36b2c9` | `01a14db` |
| Lacunas de integração com motivo por módulo (estado `JUSTIFIED`) e testes de `aws_real_records` | `docs/audit/INTEGRATION_AUDIT.md` | `95098b3` |
| Registros `UNKNOWN` do índice resolvidos pela própria evidência | índice | `c4d946b` |
| Restore do backup da vitrine fora da VPS, sem tocar a VPS | `oracle_restore_2026_12_08` | `54df1df` |
| SBOM CycloneDX, licenças e endurecimento por serviço (Trivy offline) | `supply_chain_2026_12_08` (PASS_WITH_FINDINGS) | `54df1df` |
| Lock exclusivo do projeto Compose do laboratório | `test_lab_lock.py` | `54df1df` |
| Painel com estudo do RAG, cadeia de suprimentos e restore | `test_consolidated_views.py`, prova de UI `072180420921` | `54df1df` |
| Correção de instabilidade do workload (corpo não lido antes da resposta) | suíte completa repetida | `3a5bed9` |

## Resultados por área

Todos os resultados abaixo são medições locais em laboratório. Não são desempenho de produção.

### AIOps

Prova `cloud360-aiops-study-fd779f5e28e3`, PASS_WITH_FINDINGS. Dados sintéticos: 700 séries, 22 cenários de
incidente.

- **Melhor F1 acionável:** limite estático, 0,998, mas o recall de anomalias fica em 48 %.
- **Regra implantada na VPS (`watch_floor_0.5_effect_0.05`):**
  - F1 0,911;
  - recall acionável de 100 %;
  - 0,20 alarme falso por 1000 pontos;
  - não piora a regra anterior.
- O modo da VPS continua só leitura e recomendação. As checagens `vps_watch_never_executes` e
  `remediation_policy_blocks_out_of_sandbox_and_shell` passaram.

### RAG

Causa medida: o modelo lê 128 tokens, e 112 de 158 trechos passavam disso. A variante `windows_norm` foi a única que
passou no portão de precisão sem reduzir nenhum conjunto de teste. O estudo foi reexecutado na rodada final com PASS
(`0fb8f5a28202`).

### Failover e balanceamento

Prova `cloud360-pr22-lb-44d887cabc49` (HAProxy com 3 réplicas):

- a réplica morta é marcada em 1,75 s e volta em 1,55 s;
- 0 % de falhas em 83 418 requisições durante o failover;
- uma réplica sozinha descarta 29,6 % sob a mesma carga.

### Carga

Prova `cloud360-pr15-cap-023bd6c346ed` (k6):

- joelho de saturação em 20 usuários virtuais;
- último ponto saudável: 2196 req/s com p95 de 9,2 ms;
- SLOs do k6 atendidos.

### Caos e recuperação

Prova `cloud360-pr25-chaos-ac0d87ea674b`:

- nenhuma escrita confirmada foi perdida;
- RTO de 9,5 s a 10,2 s;
- RPO de 2,2 s com backup periódico e 12,2 s com backup único;
- backup truncado detectado pelo checksum.

### Custo

- Gasto real: R$ 0.
- A prova `cloud360-pr26-finops-fe7905b89ee3` só faz estimativas, com tabela de preços hipotética e datada
  (2026-12-03): o right-sizing reduz o custo estimado de 108,12 para 18,02 por período do modelo.
- Nenhum SDK de nuvem foi carregado.

## Regressões corrigidas

- **RAG só vetorial** (`omnimind_never_answers_from_wrong_source`): falhou em `6abb39cc6be6` (rodada preservada) e
  passou em `80e1df36b2c9`, com as mesmas 19 checagens.
- **Workload intermitente** (WSAECONNABORTED): o servidor passou a ler o corpo pequeno que ficava sem leitura antes de
  responder. O teste não foi alterado.
- **Texto fixo no relatório:** o relatório de auditoria dizia "catálogo v2 bloqueado" em texto fixo e agora lê o estado
  real.
- **Auditoria recusando o próprio relatório:** na primeira execução final, a auditoria recusou o markdown porque o texto
  de limites da varredura citava prefixos literais de segredo. O texto foi reescrito e o guard continua igual.

## Lacunas

- **Resolvidas:**
  - `aws_real_records` ganhou 6 testes offline;
  - 3 registros `UNKNOWN` do índice.
- **Intencionais**, 24 com motivo escrito de no mínimo 40 caracteres, que reabrem se ficarem vencidas:
  - provas em lote sem API própria;
  - ferramentas do operador fora de API e MCP por segurança;
  - perfis de conexão real fora do painel pela regra R$ 0;
  - registros históricos.
- **Aberta:** evidência de `ecosystem_repos`. Não existe rodada de prova para o registro de pins, e justificá-la
  esconderia a falta.

## Pendências que dependem do dono

- Excluir ou desligar o billing do projeto GCP `cloud360-lab`, seguindo
  [GCP_LAB_CLEANUP.md](../runbooks/cloud360/GCP_LAB_CLEANUP.md).
- Aplicar o endurecimento do Coolify, seguindo
  [COOLIFY_HARDENING_PROPOSAL.md](../runbooks/cloud360/COOLIFY_HARDENING_PROPOSAL.md).
- Decidir sobre o socket do Docker para o Floci AWS na varredura. Hoje o ECR e o SQL do Athena ficam `UNSUPPORTED`.
- Atualizar os pins de terceiros apontados pelo scan e o endurecimento por serviço do laboratório
  ([SUPPLY_CHAIN.md](SUPPLY_CHAIN.md)).
- Adotar as recomendações do AIOps na VPS: aviso estático a 80 % e persistência antes do RCA.
- Republicar a vitrine e decidir sobre README, renomeação e push.
- Se for preciso, religar `floci` e o laboratório EKS: `docker start`, depois reaplicar o Terraform, porque o estado
  em memória se perdeu.

## Riscos

- **Coolify:** hoje só a Security List protege as portas administrativas.
- **Projeto GCP residual:** tem APIs habilitadas. O risco de custo é baixo sem recursos pagos, mas existe até a limpeza.
- **Emuladores:** um pin novo pode mudar provas já registradas, e por isso os pins ficam fixos.
- **Licenças desconhecidas no SBOM:** vêm sobretudo de binários Go sem metadado. A revisão não é parecer jurídico.
- **Rodada completa em host disputado:** pode falhar de forma transitória. O lock evita colisão entre rodadas, mas não
  evita carga de outros containers.

## Commits desde a baseline

| Commit | Descrição |
|---|---|
| `c84b330` | vitrine republicada após a reauditoria |
| `19078b3` | histórico com 77/232 |
| `36af71d` | catálogo v2 e varredura Floci (161/232) |
| `3a5bed9` | correção do workload |
| `4f52573` | estudo do AIOps |
| `01a14db` | correção do RAG |
| `95098b3` | lacunas justificadas |
| `c4d946b` | registros `UNKNOWN` |
| `54df1df` | restore, cadeia de suprimentos, lock e painel |

O fechamento desta reauditoria entra no commit seguinte.
