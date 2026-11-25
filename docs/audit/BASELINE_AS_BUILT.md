# Baseline AWS-Project como construída

Baseline local e `origin/main` confirmadas em
`f26489b14b6892c026d9749f21764f5a6fc2afb5`, sobre a versão v0.4.0.
Submódulo Enterprise em `508dbac1220a6184fa089d106c4eeb1003117c0d`,
coincidente com a referência do Git e o branch remoto `feat/floci-local-platform`.

| Área e caminho | Verificação F0 | Resultado e prioridade |
| --- | --- | --- |
| `platform/terraform/00-backend` a `06-identity` | Terraform 1.15.8, `fmt -check -recursive` | PASS de formatação. Existem sete stacks, e a rotina CI exercita 00 a 05 em Floci. Identidade 06 contém uma trilha distinta. |
| `platform/lab.py` e `platform/floci/docker-compose.yml` | Revisão de seleção de perfil e pin, Compose config | PASS de configuração. A imagem fixada é `floci/floci:2.4.0`. O runtime e digest desta sessão estão indisponíveis. Docker Desktop tem cliente instalado, porém falta o pipe do daemon Linux. |
| `gitops/` | Kustomize com overlays `floci` e `aws`, geração em cópia temporária e comparação dos YAMLs | PASS. Seis apps e um job. Revisar invariantes de valores de laboratório antes de qualquer perfil real. |
| `contracts/` | Três schemas com amostra válida e inválida | PASS em seis casos. `customer_activity.v1` está definido. Fluxo RetentIQ → broker → Argus permanece pendente, prioridade após dashboard. |
| `platform/images/` e `platform/serverless/` | Inspeção de código, manifestos e documentação de CreditScore | A jornada tem integração histórica e empacotador existente. Build e invocação ficaram SKIP no F0. |
| `ecosystem/repos.json` e `repos/enterprise-automation` | Pin do submódulo, branch remoto e índice Jarvis | PASS no pin Enterprise. Drift no checkout de CreditScore e status do master no manifesto desatualizado. Atualizações ficam para a trilha autoral. |
| `platform/terraform/05-monitoring/main.tf` | Inspeção estática de `coalesce(var.enable_amp, !local.is_emulator)` | P0 para revisão futura de AWS real. AMP fica habilitado por padrão no alvo real e exige opt-in antes de qualquer sessão futura. |
| `mcp/real.mcp.json` e `06-identity` | Inspeção estática do perfil e guardrails | O perfil real expõe execução remota de script e depende do IAM. A efetividade das denials está SKIP nesta sessão. Perfil fica fora da jornada Cloud 360 até a etapa MCP. |
| `.github/workflows/platform-floci.yml` | Workflow e execução pública consultados | CI histórico verde no commit funcional `93a6e98`. O HEAD é um commit de docs. F0 foi verificado localmente. |

## Evidência histórica

- Relatório privado `e2e-floci.json` de 06/11/2026 contém 13 verificações aprovadas.
- Relatório privado `e2e-aws.json` de 12/11/2026 contém 18 verificações aprovadas.
  A sessão de 11/11 aparece com 13/13 no [registro histórico](../AWS_REAL_SESSION.md).
  As contagens são de sessões distintas.
- Job histórico [platform-floci](https://github.com/Yuri-Fernando/AWS-Project/actions/runs/43321619666).
  A execução nova completa do laboratório ficou SKIP por indisponibilidade do Docker.
  Veja hashes dos relatórios e os checks F0 no [índice](../evidence/cloud360/index.json).

## Revalidação em 24/11/2026 · PR-02

Docker Linux voltou a responder. Passaram `terraform fmt -check`, Compose
da baseline e Kustomize nos dois overlays. A prova S3 isolada ficou
PASS · data plane local com Floci 2.4.0. O rerun amplo de EKS, workloads e
serverless ficou PASS · 13/13. O relatório histórico permaneceu
preservado. O teste de inferência confirmou uma gravação sintética no DynamoDB
emulado do laboratório existente. O kubeconfig e a saída desta reexecução
ficaram em pasta temporária durante o teste. Consulte a revalidação no
[índice](../evidence/cloud360/index.json).

## Integração de atividade em 24/11/2026 · PR-06

O comando do [runbook](../runbooks/cloud360/CUSTOMER_ACTIVITY.md) valida
a primeira jornada local do contrato customer_activity.v1. RetentIQ
InMemoryBus → Floci Pub/Sub → Argus Bronze passou 39 verificações
do run, com reentrega por NACK, deduplicação SQLite, quarentena e leitura
de retorno do Parquet. O escopo do F0 permanece documentado como histórico.
