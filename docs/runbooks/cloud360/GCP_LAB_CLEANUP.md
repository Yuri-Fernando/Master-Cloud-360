# Verificação e limpeza do projeto GCP `cloud360-lab`

Procedimento preparado conforme a REAUDITORIA §8.3. Os comandos das etapas 1 a 4 são só leitura. A etapa 6 só roda
depois de um "sim" explícito.

## Execução em 09/12/2026 (autorizada pelo dono)

| Verificação | Resultado |
|---|---|
| Estado antes | `ACTIVE`, criado em 08/12/2026, faturamento ligado |
| Cloud Run (serviços e jobs), Artifact Registry, buckets, tópicos Pub/Sub | nenhum |
| Compute, Cloud SQL, GKE, Cloud Functions | APIs desligadas, logo sem recurso desses tipos |
| Contas de serviço | só a padrão do Compute, criada pelo Google |
| Ação | `gcloud projects delete` (etapa 6, caminho 2) |
| Estado depois | `DELETE_REQUESTED`, faturamento `false`; restaurável por cerca de 30 dias |
| Outros projetos da conta | não tocados |

Saída mascarada em `_private/cloud360/evidence/gcp_cleanup/`, com hash no índice (chave `gcp_lab_cleanup_2026_12_09`).
As provas históricas do Cloud Run (15/15 e o `down`) continuam sendo a base da classificação "real validado e desligado".

## O que o projeto recebeu (pelo código e pelas evidências)

| Recurso | Criado por | Removido? | Evidência |
|---|---|---|---|
| Serviço Cloud Run `cloud360-scoring` (us-central1, privado, mínimo 0 e máximo 1 instância) | `cloud360/gcp_deploy_proof.py --target gcp --action up` | Sim | `cloud360-deploy-gcp-gcp-down-b320f75a131e` PASS: serviço e repositório listados como ausentes |
| Repositório Artifact Registry `cloud360-lab` (docker, us-central1) | idem | Sim | idem |
| APIs habilitadas (Cloud Run, Artifact Registry e as que o `gcloud` pediu para habilitar) | primeira execução | Não: APIs não são removidas pelo `down` | inferido do fluxo; confirmar na etapa 2 |
| Logs do Cloud Run no Cloud Logging | execução | Expiram pela retenção padrão do bucket `_Default` | confirmar na etapa 3 |
| Contas de serviço padrão (Compute, Cloud Run) | criadas pelo Google ao habilitar APIs | Não | confirmar na etapa 2 |

A imagem foi enviada por `docker push` direto da máquina do dono, sem Cloud Build. Por isso não se espera bucket
`*_cloudbuild`, mas a etapa 3 confere.

## 1. Preparação (local, sem nuvem)

- Usar só o login interativo do dono: `gcloud auth login`. Nenhuma credencial é gravada no repositório.
- Fixar o projeto na sessão: `gcloud config set project <id do cloud360-lab>`. O id real fica fora do Git, e a
  evidência registra só o id mascarado.
- Abrir uma pasta de evidência em `_private/cloud360/evidence/gcp_cleanup/`.

## 2. Inventário e serviços ativos (só leitura)

```bash
gcloud projects describe <id> --format="value(lifecycleState,createTime)"
gcloud services list --enabled --format="value(config.name)"
gcloud run services list --platform managed --format="value(metadata.name,region)"
gcloud run jobs list --format="value(metadata.name)"
gcloud artifacts repositories list --format="value(name,format,location)"
gcloud functions list --format="value(name)"
gcloud iam service-accounts list --format="value(email,disabled)"
gcloud asset search-all-resources --scope=projects/<id> --format="value(assetType,name)"   # se a API Cloud Asset estiver ligada
```

O último comando lista qualquer recurso indexado, inclusive tipos que este roteiro não previu. Se a API Cloud Asset
estiver desligada, ligá-la é uma escrita e só pode ser feito com autorização.

## 3. Recursos residuais que costumam gerar custo

```bash
gcloud compute instances list
gcloud compute disks list
gcloud compute snapshots list
gcloud compute images list --no-standard-images
gcloud compute addresses list                 # IP estático reservado e sem uso é cobrado
gcloud compute forwarding-rules list
gcloud storage buckets list                   # inclui *_cloudbuild e artifacts.* se existirem
gcloud sql instances list
gcloud container clusters list
gcloud logging buckets list --location=global
gcloud scheduler jobs list --location=us-central1
gcloud pubsub topics list
```

## 4. Billing (só leitura)

```bash
gcloud billing projects describe <id> --format="value(billingEnabled,billingAccountName)"
```

No console: Faturamento → Relatórios, filtrando pelo projeto nos últimos 90 dias, e conferir orçamentos e alertas.
Sem gasto e sem recurso pago na etapa 3, a exclusão é só higiene, não economia.

## 5. Evidências a preservar antes de excluir

- Já preservadas e indexadas: os artefatos `cloud360-deploy-gcp-gcp-up-d29c26b98ada` (15/15) e
  `…-gcp-down-b320f75a131e`, além das capturas do painel e do registro em `docs/runbooks/cloud360/CLOUD_DEPLOY_KITS.md`.
- Salvar a saída das etapas 2 a 4, com id e e-mails mascarados, em `_private/cloud360/evidence/gcp_cleanup/<run>.json`,
  com SHA-256 no índice. A classificação "real validado e desligado" continua apoiada nessas provas, não no projeto
  vivo.

## 6. Exclusão (somente com autorização expressa)

Há dois caminhos, do mais leve ao definitivo:

1. Desligar o billing do projeto (`gcloud billing projects unlink <id>`). Os recursos param, e nada é apagado.
2. Excluir o projeto (`gcloud projects delete <id>`). O projeto entra em `DELETE_REQUESTED` e pode ser restaurado por
   cerca de 30 dias (`gcloud projects undelete <id>`). Depois disso a exclusão é definitiva.

Antes do passo 2, confirmar que nenhum outro sistema usa o projeto: contas de serviço com chaves externas,
domínios verificados, OAuth clients e integrações.

## 7. Verificação posterior

```bash
gcloud projects describe <id> --format="value(lifecycleState)"   # DELETE_REQUESTED
gcloud billing projects describe <id>                              # billingEnabled: false
```

Rodar de novo `tools.capability_audit` e conferir que o painel continua mostrando GCP como "real validado e
desligado", com as provas históricas e sem recurso ativo. Registrar a execução no índice e no histórico.
