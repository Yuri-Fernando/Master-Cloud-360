# F17 · Contratos de conexão MCP por provedor e checklist de autorização

Este documento prepara a sessão conjunta do gate `MCP_CONNECTION_READY`. Ele
não conecta nada. Nenhum MCP foi instalado ou ativado, nenhuma conta real foi
acessada e nenhum `.mcp.json` foi escrito na raiz para preparar este gate.

## Estado de partida

| Interface | Estado | Evidência |
| --- | --- | --- |
| `cloud360-local` (stdio, somente leitura, 6 ferramentas) | `LOCALLY_TESTED` | `cloud360-pr11-f6d0f789b890` (`pr11.rerun_2026_12_03`) |
| Perfil `free` (Floci AWS) | Configurado, validação parcial | [mcp/README.md](../../mcp/README.md) |
| Perfil `agent-toolkit` (só documentação) | Testado em 10/11/2026 | idem |
| Perfil `real` (AWS) | Testado em 12/11/2026. Hoje inativo | idem. Depende de sessão MFA de 1 h |
| Azure, GCP, OCI reais | `NOT_CONFIGURED` | Sem perfil, sem identidade e sem servidor escolhido |

## Contrato comum a todo provedor

Toda conexão real passa por estes requisitos. Se algum falhar, a conexão não é feita.

1. **Identidade dedicada e somente leitura.** Nada de usuário pessoal, chave de
   root ou papel de administrador. A identidade existe só para o MCP.
2. **Credencial de curta duração.** Ela deve expirar em até 1 h sempre que o
   provedor permitir, e nunca fica gravada no repositório, no Drive ou em logs.
   Os registros guardam só o nome do perfil ou da variável.
3. **Barreira no provedor, não só no cliente.** Uma flag `--read-only` do
   servidor não basta. A política do provedor tem que negar escrita.
4. **Escopo mínimo.** Uma conta, assinatura, projeto ou compartimento de lab,
   numa região só.
5. **Custo zero verificável.** A leitura usa só APIs de controle sem cobrança.
   Não se lê log ou métrica cobrada por consulta, não se cria recurso e não se
   ativa serviço.
6. **Servidor fixado.** Versão exata (`==` ou `@x.y.z`) e origem oficial do
   provedor ou do mantenedor. O nome e a licença são revisados na sessão.
7. **Ativação reversível.** `tools/mcp_profile.py off` remove o perfil. A
   credencial é revogada no provedor ao fim da sessão.
8. **Prova registrada.** O `tools/mcp_smoke.py` roda o fluxo `initialize →
   tools/list → 1 leitura`. O resultado vai para o índice de evidências com
   PASS, FAIL ou SKIP, o escopo e o SHA.
9. **Fronteira de escrita.** Escrita na nuvem real continua sendo papel do
   Terraform com role de deploy e MFA, nunca do MCP. Remediação automática fica
   restrita a recursos descartáveis do lab local.

## Contratos por provedor

### AWS (perfil `real`, já desenhado)

- Identidade: role `argus-platform-lab-mcp-readonly` com `ReadOnlyAccess` e
  `free-plan-guard`, que nega criações caras com `aws:ViaAWSMCPService = true`.
- Credencial: `python tools/mcp_session.py` (o usuário digita o MFA) gera o
  perfil `argus-lab-mcp` válido por 1 h.
- Servidores: `mcp-proxy-for-aws-cli==1.7.0` (AWS MCP Server gerenciado),
  `awslabs.eks-mcp-server@0.2.1` sem `--allow-write` e
  `hashicorp/terraform-mcp-server:1.4.1`.
- A verificar na sessão: a role e a policy ainda existem com o mesmo conteúdo
  (leitura de IAM pelo usuário, não por mim). Também a data de fim do Free Plan
  (2027-05-05) e se a sessão consome créditos.
- Teste de conexão (pronto desde 04/12/2026, roda só na sessão conjunta):

  ```powershell
  python tools/mcp_session.py   # o dono digita o MFA; perfil argus-lab-mcp de 1 h
  py -3.10 -B tools/aws_connection_check.py --profile argus-lab-mcp --i-authorize-real-aws
  ```

  Sem a flag, nada sai da máquina. O script confere a identidade
  (`sts:GetCallerIdentity`) e para se não for a role somente leitura. Depois
  pede um `ec2:CreateVpc` com `DryRun=True` e espera a negação, lê a role e a
  `free-plan-guard` no IAM e faz o inventário de "nada rodando" (EC2, EBS,
  EIP, NAT, EKS, Lambda, RDS e DynamoDB) em todas as regiões habilitadas.
  Usa só APIs de controle gratuitas. Não chama Cost Explorer, CloudWatch nem
  S3, não cria nada e não deixa nada rodando. A evidência fica em
  `_private/cloud360/evidence/gate_aws`, com a conta mascarada.

### Azure

- Identidade sugerida: service principal ou identidade de usuário com o papel
  interno **Reader**, restrito a um resource group de lab ou a uma assinatura
  sem recursos pagos.
- Credencial: login interativo de curta duração (`az login` pelo usuário). Sem
  segredo de cliente gravado em arquivo.
- Servidor: a escolher na sessão, entre opções oficiais da Microsoft, com
  versão fixada.
- Risco a revisar: algumas leituras de monitoramento (Log Analytics) são
  cobradas por volume consultado. Ficam fora do escopo.

### Google Cloud

- Identidade sugerida: conta de serviço com **roles/viewer** num projeto de lab,
  ou **roles/browser** se só a hierarquia for necessária. A conta é usada por
  impersonação, sem chave JSON baixada.
- Credencial: `gcloud auth` do usuário com impersonação de curta duração.
- Servidor: a escolher na sessão, com versão fixada.
- Risco a revisar: Cloud Logging e BigQuery podem gerar cobrança ou sair da
  cota gratuita. Ficam fora do escopo.

### OCI

- Identidade sugerida: grupo dedicado com a política `Allow group <grupo> to
  inspect all-resources in compartment <lab>`. A política sobe para `read`
  só se a leitura de detalhes for necessária.
- Credencial: chave de API dedicada ao grupo, guardada fora do repositório e
  revogada ao fim. Outra opção é um token de sessão (`oci session authenticate`).
- Servidor: a escolher na sessão, com versão fixada.
- Contexto: o Floci OCI (PR-20) aceita requisições sem verificar assinatura.
  O comportamento de autenticação real **não** foi testado aqui.

## Checklist de autorização (sessão conjunta)

Cada item precisa de um "sim" explícito do dono do projeto. Ele vale para um
provedor por vez.

- [ ] Provedor e escopo (conta, assinatura, projeto ou compartimento e região) definidos.
- [ ] Confirmado que a conta não tem crédito promocional que a sessão consumiria, ou que esse consumo foi aceito.
- [ ] Identidade somente leitura criada **pelo usuário**, e a política conferida na tela do provedor.
- [ ] Servidor MCP escolhido, com origem, versão fixada e licença revisadas.
- [ ] `@devops` aplica o perfil (`tools/mcp_profile.py <perfil>`) e o Claude Code pede confirmação ao abrir.
- [ ] Teste de fumaça só com leitura (`tools/mcp_smoke.py <perfil>`), com resultado indexado.
- [ ] Teste negativo: uma tentativa de escrita é negada pelo provedor, e o erro é registrado.
- [ ] Encerramento com `tools/mcp_profile.py off`, revogação ou expiração da credencial e registro no histórico.

## O que continua bloqueado

| Item | Estado | Decisão pendente |
| --- | --- | --- |
| Conexões reais (AWS, Azure, GCP, OCI) | `BLOCKED_BY_AUTHORIZATION` | Sessão conjunta |
| Socket do Docker no Floci (invoke do Lambda, serviços em container do OCI) | `BLOCKED_BY_AUTHORIZATION` | Segurança do host ([Lab A](../runbooks/cloud360/SERVERLESS_LAB_A.md#bloqueios-registrados)) |
| Instalação de servidores MCP novos | Proibida até a sessão | — |
