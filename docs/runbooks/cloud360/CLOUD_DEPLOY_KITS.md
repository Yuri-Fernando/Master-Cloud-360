# Kits de deploy nas nuvens e seção Nuvens do dashboard

Três kits publicam a mesma API de score em três nuvens: o mesmo `scoring_core.py` com o mesmo
`adapters.py`. Cada kit tem um alvo local, que custa R$ 0 e roda sempre, e um alvo real. O alvo real
só roda na sessão conjunta com o dono, com uma flag explícita. Todos seguem o mesmo contrato:

| Ação | O que faz |
|---|---|
| `--action full` (padrão) | Sobe, chama, compara com o core byte a byte, derruba e verifica que nada ficou. |
| `--action up` | Sobe e chama, depois **mantém no ar** e grava `_private/cloud360/live/<provedor>-<alvo>.json`. A pilha expira no dia seguinte. |
| `--action down` | Derruba a pilha mantida, verifica zero e apaga o arquivo de status. |

Se o `up` falhar em qualquer check, o kit derruba o que criou na mesma execução. Um segundo `up` com
uma pilha já mantida é recusado.

## Kits

| Kit | Local (R$ 0) | Real (sessão conjunta) | Guardas |
|---|---|---|---|
| AWS · [`aws_deploy_proof.py`](../../../cloud360/aws_deploy_proof.py) | Floci AWS em loopback (Terraform) | Lambda python3.11 com alias `live`, HTTP API com throttling, role mínima e log de 1 dia | `allowed_account_ids`, prefixo `argus-platform-cloud360` (o único nome que o papel de deploy pode criar), sessão MFA de 1 h |
| Google Cloud · [`gcp_deploy_proof.py`](../../../cloud360/gcp_deploy_proof.py) | A mesma imagem de [`Dockerfile.cloudrun`](../../../cloud360/serverless/Dockerfile.cloudrun), endurecida em loopback | Cloud Run privado (`--no-allow-unauthenticated`, mínimo 0 e máximo 1 instância) vindo do Artifact Registry da mesma região | `--project` explícito, APIs nunca são ativadas pelo kit, token só em memória com `DOCKER_CONFIG` descartável, chamada sem token precisa dar 401/403 |
| Azure · [`azure_deploy_proof.py`](../../../cloud360/azure_deploy_proof.py) | O `function_app.py` sem alteração, rodando num host substituto documentado ([`azure_local_host.py`](../../../cloud360/serverless/azure_local_host.py)) em contêiner endurecido | Function App Linux no plano Consumption, Application Insights desligado, storage TLS 1.2 sem acesso público, tudo no grupo `cloud360-lab-rg` | `--tenant` e `--subscription` precisam bater com `az account show` antes de criar ou apagar; outro diretório é recusado sem criar nada; chave da função só em memória; chamada sem chave precisa dar 401 |

O host substituto da Azure **não é** o runtime real do Azure Functions. Ele só importa o
`function_app.py` original com um stub mínimo de `azure.functions` e recusa chamadas sem
`x-functions-key`, como o nível FUNCTION faz. Quem prova o runtime real é o alvo `azure`.

## Comandos

```bash
# Local, R$ 0
py -3.10 -B -m cloud360.aws_deploy_proof   --action up      # Floci AWS
py -3.10 -B -m cloud360.gcp_deploy_proof   --action up      # contêiner Cloud Run
py -3.10 -B -m cloud360.azure_deploy_proof --action up      # pacote da Function

# Real: só na sessão conjunta; IDs reais nunca entram em arquivo versionado
py -3.10 -B -m cloud360.aws_deploy_proof   --target aws   --profile <sessão MFA> --account-id <12 dígitos> --i-authorize-real-aws --action up
py -3.10 -B -m cloud360.gcp_deploy_proof   --target gcp   --project <id> --i-authorize-real-gcp --action up
py -3.10 -B -m cloud360.azure_deploy_proof --target azure --tenant <guid> --subscription <guid> --i-authorize-real-azure --action up

# Derrubar: o mesmo comando com --action down (o dashboard mostra o comando de cada pilha)
```

## Seção Nuvens

A seção **Nuvens** do dashboard (`/api/v1/clouds`, ferramenta MCP `cloud360_platform` com
`section=clouds`) mostra, por provedor, o emulador local e a nuvem real lado a lado. Cada slot traz
estado (no ar, desligada, expirada), serviço, região, endpoint, desde quando está no ar, expiração,
recursos, latência, a última prova e o comando de desligamento. O seletor **Conta** filtra uma conta
(`?account=<id>`). Um id desconhecido devolve 400.

As contas vêm de [`cloud_accounts.example.json`](../../../cloud360/cloud_accounts.example.json), que é
versionado e não tem nenhum ID real. Para trocar os rótulos, copie esse arquivo para
`_private/cloud360/cloud_accounts.json`. O carregador recusa campos com nome de segredo (`key`, `token`,
`secret`, `password`, `credential`). Na saída da API, campos com esses nomes são removidos e IDs de
conta AWS de 12 dígitos e GUIDs são mascarados, ficando só os últimos 4 caracteres. Um status fora do
contrato aparece como inválido, sem o conteúdo.

O painel não chama nuvem, não executa CLI e não lê arquivos de credencial. Ele só lê os arquivos de
status que as provas gravam e a evidência mais recente de cada alvo em `_private/cloud360/evidence/deploy_<provedor>/`.

## Provas locais

| Prova | Resultado |
|---|---|
| `cloud360-deploy-aws-floci-up-affd8fdf4bef` e `…-down-531d08701a62` | PASS: up mantido, status gravado; down com estado vazio e Floci removido |
| `cloud360-deploy-gcp-local-full-29aa61988666` | PASS 9/9: imagem de 175,2 MB (limite 500 MB), usuário 65534, resposta igual ao core, 400, 405, SIGTERM com saída 0 |
| `cloud360-deploy-azure-local-full-1aad24885c59` | PASS 10/10: zip com 5 arquivos, rota em processo, contêiner com 200/400/405/401, SIGTERM com saída 0 |
| `cloud360-pr16-ui-862457206a6c` | PASS: seção Nuvens renderizada em desktop e celular, sem erro e sem rolagem horizontal |

Testes: `test_clouds.py` (11), `test_gcp_deploy.py` (8), `test_azure_deploy.py` (9) e `test_aws_deploy.py` (8).
A suíte completa tem 250 testes, todos verdes.

## Sessão real de 08/12/2026

As três nuvens reais ficaram no ar ao mesmo tempo, junto com os três emuladores. O painel mostrou
**3 reais + 3 emuladores** e depois as 6 pilhas foram destruídas com verificação.

| Nuvem | Up | Down | Mediana com aquecimento (Brasil → EUA) |
|---|---|---|---|
| AWS | `cloud360-deploy-aws-aws-up-f6768d56dfa6` PASS 12/12 | `…-aws-down-fa9b30124ea6` PASS: estado vazio, recursos removidos, nada cobrável na região | 750 ms |
| Google Cloud | `cloud360-deploy-gcp-gcp-up-d29c26b98ada` PASS 15/15: chamada sem token → 403 | `…-gcp-down-b320f75a131e` PASS: serviço e repositório removidos | 447 ms |
| Azure | `cloud360-deploy-azure-azure-up-1a807bda11c3` PASS 13/13: tenant fixado, chamada sem chave → 401 | `…-azure-down-2d9bfa20cf02` PASS: o grupo não existe mais | 734 ms |

A captura somente leitura `cloud360-clouds-live-fcd6e1505d4f` traz as telas e o inventário de cada nuvem com IDs
mascarados. As telas públicas estão em [`docs/evidence/cloud360/clouds/`](../../evidence/cloud360/clouds/).

![Seção Nuvens com as três nuvens reais no ar](../../evidence/cloud360/clouds/clouds-live-nuvens-desktop.png)

Achados que só apareceram na conta real:

- **AWS:** o papel `argus-platform-lab-deployer` cria a role da Lambda, mas não tem `iam:ListRolePolicies`, que o
  Terraform usa logo depois de criar e antes de apagar. A primeira tentativa deixou 3 itens de custo zero, que foram
  removidos com verificação. A sessão seguiu com o perfil `argus-lab`, o mesmo de 12/11, sem mudar a IAM. Quando o
  `destroy` falha, o kit agora guarda o state.
- **Segurança:** o padrão `argus-platform-*` também cobre o próprio deployer, que poderia reescrever a sua policy.
  A correção (leituras restritas e `Deny` de autoalteração) está em
  [`docs/audit/proposals/`](../../audit/proposals/2026-12-08-deployer-iam-reads-and-self-protection.patch). Ela não
  foi aplicada, por decisão do dono.
- **Azure:** uma assinatura nova não tem `Microsoft.Storage` nem `Microsoft.Web` registrados. O registro é gratuito,
  e o kit agora confere esses provedores antes de criar.

## Oracle: vitrine permanente

A quarta nuvem não usa kit de prova: ela hospeda a vitrine pública somente leitura do painel, que fica no ar o
tempo todo na VPS Always Free. Na vitrine, AWS, Google Cloud e Azure aparecem como **nuvem real desligada após
validação**, com a última prova como evidência histórica. Detalhes em [ORACLE_SHOWCASE.md](ORACLE_SHOWCASE.md).
