# Decisões que dependem do dono

Separado do trabalho concluído. Nada abaixo foi executado. Cada item precisa de autorização específica.

## Pendentes nesta etapa (crédito)

| # | Decisão | Por que importa | Opções |
|---|---|---|---|
| 1 | Aplicar os patches propostos no RiskCredit (horizonte `pd-12m`, holdout intocado, PSI temporal, hash do JSON) | O laboratório só **registra** os achados; a especificação proíbe alterar upstream sem autorização | aplicar num branch do RiskCredit · manter como achado |
| 2 | Aprovação humana real do champion RiskCredit | Continua `PendingManualApproval`/HIGH; nenhum fluxo aqui aprova | manter pendente (recomendado) · revisão independente fora do laboratório |
| 3 | Licença dos repositórios próprios reutilizados (só o ArgusAI tem LICENSE) | O reúso local foi autorizado ("são meus repos, pode usar"); publicação exige licença explícita | adicionar licença · manter privado |
| 4 | Tornar o guia de estudo público | O guia não cita empresa, cliente nem números de cliente; ainda assim, o dono decide o que expor | publicar com o repo · mover para pasta privada |
| 5 | Gravar a demo local | A especificação permite gravar só com autorização | gravar · usar só o fallback offline |

## Pendentes herdadas (registradas antes, ainda abertas)

| Item | Situação registrada | Onde |
|---|---|---|
| GCP e Coolify | proposta e procedimento prontos, aguardando autorização | [CLOUD360_STATUS](../../progress/CLOUD360_STATUS.md) (REAUDITORIA §8) |
| Socket do Docker | concedido só ao perfil `floci-aws-lambda` (04/12/2026); nenhum privilégio novo nesta etapa | status, PR-19 |
| Pins e vulnerabilidades de imagens | 7 críticas restantes após a atualização de 04/12; trocas exigem decisão | [SUPPLY_CHAIN](../../audit/SUPPLY_CHAIN.md) |
| AIOps na VPS | túnel local em 29090; qualquer mudança na VPS exige autorização | status |
| Push, PR, publicação da vitrine, renomeação de repositórios | não feitos (proibidos sem autorização) | este documento |
| Pins remotos (`PIN_REMOTE_NOT_CHECKED`) | verificar exige `git fetch` (rede), não feito | [REPO_PIN_PROOF.public.json](REPO_PIN_PROOF.public.json) |
