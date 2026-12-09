# Decisões que dependem do dono

Separado do trabalho concluído. Nada abaixo foi executado. Cada item precisa de autorização específica.

## Pendentes nesta etapa (crédito)

| # | Decisão | Por que importa | Opções |
|---|---|---|---|
| 1 | Aplicar o patch P0 no RiskCredit ([`docs/patches/riskcredit`](../../patches/riskcredit/README.md)): seleção na validação do treino, card `riskcredit-pd-1m` com `target_horizon_months` e `served_artifacts_sha256` | Patch **preparado e validado em cópia do pin** (40 testes, pipeline completo, mesmo modelo servido); o upstream não foi alterado | aplicar num branch do RiskCredit · manter como achado |
| 1a | Coordenar o renome `riskcredit-pd-1m` com o Credit Score e o registry do Master | Os consumidores leem `model_name` | renomear nos três no mesmo ciclo · manter o nome e só acrescentar `target_horizon_months` |
| 1b | Alinhar economia e PD ao mesmo horizonte (E09) | `economics` usa taxas anuais sobre PD de 1 mês | PD de 12 meses via hazard constante (premissa) · taxas mensais |
| 2 | Aprovação humana real do champion RiskCredit | Continua `PendingManualApproval`/HIGH; nenhum fluxo aqui aprova | manter pendente (recomendado) · revisão independente fora do laboratório |
| 3 | Licença dos repositórios próprios reutilizados (só o ArgusAI tem LICENSE) | O reúso local foi autorizado ("são meus repos, pode usar"); publicação exige licença explícita | adicionar licença · manter privado |
| 4 | Tornar o guia de estudo público | O guia não cita empresa, cliente nem números de cliente; ainda assim, o dono decide o que expor | publicar com o repo · mover para pasta privada |
| 5 | Gravar a demo local | A especificação permite gravar só com autorização | gravar · usar só o fallback offline |

## Pendentes herdadas (registradas antes, ainda abertas)

| Item | Situação registrada | Onde |
|---|---|---|
| GCP | **resolvido em 09/12/2026:** inventário só de leitura sem recurso residual; projeto do laboratório excluído (`DELETE_REQUESTED`, faturamento desligado) | [GCP_LAB_CLEANUP](../../runbooks/cloud360/GCP_LAB_CLEANUP.md), chave `gcp_lab_cleanup_2026_12_09` |
| Coolify | fica com o autor, para depois (09/12/2026); até lá, proteção indireta pela Security List da OCI | [proposta](../../runbooks/cloud360/COOLIFY_HARDENING_PROPOSAL.md) |
| Socket do Docker | concedido só ao perfil `floci-aws-lambda` (04/12/2026); nenhum privilégio novo nesta etapa | status, PR-19 |
| Pins e vulnerabilidades de imagens | 7 críticas restantes após a atualização de 04/12; trocas exigem decisão | [SUPPLY_CHAIN](../../audit/SUPPLY_CHAIN.md) |
| AIOps na VPS | túnel local em 29090; qualquer mudança na VPS exige autorização | status |
| Push, PR, publicação da vitrine, renomeação de repositórios | não feitos (proibidos sem autorização) | este documento |
| Pins remotos (`PIN_REMOTE_NOT_CHECKED`) | verificar exige `git fetch` (rede), não feito | [REPO_PIN_PROOF.public.json](REPO_PIN_PROOF.public.json) |
