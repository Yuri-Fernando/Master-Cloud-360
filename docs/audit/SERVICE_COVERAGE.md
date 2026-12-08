# Cobertura de serviços do catálogo v2

Gerado por `py -3.10 -B -m cloud360.coverage --markdown docs/audit/SERVICE_COVERAGE.md` a partir do catálogo canônico importado (`_private/cloud360/catalog/catalog-v2.json`). Cada nível vem de uma execução PASS registrada no índice de evidências com o SHA-256 do artefato conferido; nada aqui eleva um nível.

Fonte: catálogo v2, SHA-256 `e253511ae827042f3de6615da747b051d4096fcc1465333a880e39c2ba012d5a`.

**161 de 232 serviços com alguma prova (69.4%)**; 71 sem prova, cada um com justificativa abaixo.

## Por nível

| Nível | Serviços |
|---|---:|
| Real ativo agora | 1 |
| Real validado e desligado | 8 |
| Plano de dados provado no emulador | 43 |
| Plano de controle provado no emulador | 56 |
| Padrão provado com equivalente open source local | 53 |
| Sem prova | 71 |

## Por provedor

| Provedor | Com prova | Plano de dados | Plano de controle | Open source | Real | Sem prova | Cobertura |
|---|---:|---:|---:|---:|---:|---:|---:|
| AWS | 51 | 13 | 25 | 9 | 4 | 7 | 87.9% |
| Azure | 38 | 9 | 12 | 15 | 2 | 20 | 65.5% |
| GCP | 36 | 10 | 9 | 15 | 2 | 22 | 62.1% |
| OCI | 36 | 11 | 10 | 14 | 1 | 22 | 62.1% |

## Por categoria

| Categoria | Com prova | Total |
|---|---:|---:|
| ai | 8 | 16 |
| api | 3 | 4 |
| bi | 4 | 4 |
| compute | 8 | 8 |
| containers | 12 | 16 |
| cost | 7 | 12 |
| data | 2 | 12 |
| database | 17 | 24 |
| developer | 8 | 12 |
| edge | 2 | 8 |
| functions | 4 | 4 |
| governance | 3 | 4 |
| integration | 8 | 8 |
| iot | 1 | 4 |
| messaging | 16 | 16 |
| network | 14 | 16 |
| observability | 16 | 16 |
| search | 1 | 4 |
| security | 17 | 24 |
| storage | 7 | 12 |
| workflow | 3 | 8 |

## Por relevância de mercado (catálogo v2)

| Faixa | Com prova | Total |
|---|---:|---:|
| P0 | 75 | 92 |
| P1 | 70 | 100 |
| P2 | 16 | 40 |

## Serviços sem prova e por quê

### DOCKER_SOCKET_WITHHELD (4)

O emulador implementa, mas precisa do socket do Docker, negado por política ao floci-aws. Destravaria: autorização explícita para um perfil isolado com socket.

| Serviço | Nome | Faixa | Razão |
|---|---|---|---|
| `aws.container-registry` | ECR | P0 | Criar e descrever o repositório funcionaram; apagar exige o registro de apoio que o Floci inicia pelo socket. |
| `aws.managed-container-jobs` | ECS RunTask/Fargate | P1 | RunTask aceito, mas a tarefa não sobe (TaskFailedToStart): o Floci roda tarefas como contêineres irmãos. |
| `aws.query-on-object-storage` | Athena | P0 | A consulta do Athena falha ao abrir o socket (java.net.SocketException): o motor de SQL roda num contêiner. |
| `aws.warehouse` | Redshift | P0 | CreateCluster do Redshift tenta iniciar um contêiner e falha sem o socket. |

### NOT_IN_PINNED_IMAGE (7)

Consta do README atual do emulador, mas a imagem fixada no laboratório devolve 404. Destravaria: atualizar a imagem num ambiente isolado, com rollback, e repetir a varredura.

| Serviço | Nome | Faixa | Razão |
|---|---|---|---|
| `azure.block-storage` | Managed Disks | P2 | Microsoft.Compute/disks devolve 404 na floci-az 0.17.0 ("Unsupported Microsoft.Compute path"). |
| `azure.iot-message-ingestion` | Azure IoT Hub | P2 | Microsoft.Devices/IotHubs devolve 404 na floci-az 0.17.0. |
| `azure.managed-container-jobs` | Container Apps Jobs | P1 | Microsoft.App/jobs devolve 404 na floci-az 0.17.0. |
| `azure.scheduler` | Logic Apps recurrence | P1 | Microsoft.Logic/workflows (recorrência do Logic Apps) devolve 404 na floci-az 0.17.0. |
| `azure.search-engine` | Azure AI Search | P2 | Microsoft.Search devolve 404 na floci-az 0.17.0. |
| `azure.workflow-orchestration` | Logic Apps | P0 | Microsoft.Logic/workflows devolve 404 na floci-az 0.17.0. |
| `gcp.budgets` | Cloud Billing Budgets | P0 | As contas de faturamento respondem, mas a rota de budgets não existe na floci-gcp 0.13.0. |

### NO_FREE_EMULATOR (42)

Nenhum emulador do Floci nem emulador oficial gratuito cobre este produto. Destravaria: um emulador que o implemente; sem isso só nuvem real (custo ou crédito).

| Serviço | Nome | Faixa | Razão |
|---|---|---|---|
| `aws.artifact-packages` | CodeArtifact | P2 | Repositórios de pacotes (CodeArtifact, Azure Artifacts, Artifact Registry para pacotes, OCI Artifacts): nenhum emulador do laboratório expõe a API de pacotes. |
| `azure.artifact-packages` | Azure Artifacts | P2 | Repositórios de pacotes (CodeArtifact, Azure Artifacts, Artifact Registry para pacotes, OCI Artifacts): nenhum emulador do laboratório expõe a API de pacotes. |
| `azure.budgets` | Azure Budgets | P0 | Azure Budgets e OCI Budgets não estão nos emuladores; AWS Budgets provou o plano de controle. |
| `azure.data-catalog` | Microsoft Purview | P1 | Purview, Dataplex e OCI Data Catalog não têm emulador; o Glue Data Catalog da AWS tem prova de plano de dados no Floci. |
| `azure.data-governance` | Microsoft Purview | P2 | Purview, Dataplex e OCI Data Catalog/IAM não têm emulador; a Lake Formation da AWS provou concessões no Floci. |
| `azure.file-storage` | Azure Files | P1 | Azure Files, Filestore e OCI File Storage não estão nos emuladores; o EFS da AWS provou o plano de controle. |
| `azure.managed-distributed-relational` | Cosmos DB / Azure SQL hyperscale | P2 | Cosmos DB/Azure SQL Hyperscale, Spanner/AlloyDB e Autonomous Database não são emulados; o Aurora da AWS provou o plano de controle. |
| `azure.query-on-object-storage` | Synapse Serverless SQL | P0 | Consulta SQL sobre arquivos no armazenamento de objetos: Synapse Serverless, tabelas externas do BigQuery e OCI Data Flow não são emulados. |
| `azure.security-posture` | Defender for Cloud | P1 | Defender for Cloud, Security Command Center e Cloud Guard não têm emulador; o Security Hub do Floci provou habilitar e descrever. |
| `azure.warehouse` | Synapse Analytics | P0 | Synapse e Autonomous Data Warehouse não têm emulador; o BigQuery do floci-gcp provou linhas gravadas e lidas (o SQL exige o socket). |
| `gcp.artifact-packages` | Artifact Registry | P2 | Repositórios de pacotes (CodeArtifact, Azure Artifacts, Artifact Registry para pacotes, OCI Artifacts): nenhum emulador do laboratório expõe a API de pacotes. |
| `gcp.asset-inventory` | Cloud Asset Inventory | P0 | Cloud Asset Inventory não está no floci-gcp. |
| `gcp.configuration-policy` | Organization Policy | P1 | Organization Policy não está no floci-gcp. |
| `gcp.data-catalog` | Knowledge Catalog (Dataplex) | P1 | Purview, Dataplex e OCI Data Catalog não têm emulador; o Glue Data Catalog da AWS tem prova de plano de dados no Floci. |
| `gcp.data-governance` | Dataplex / Org Policy | P2 | Purview, Dataplex e OCI Data Catalog/IAM não têm emulador; a Lake Formation da AWS provou concessões no Floci. |
| `gcp.dns` | Cloud DNS | P2 | Cloud DNS não está no floci-gcp. |
| `gcp.file-storage` | Filestore | P1 | Azure Files, Filestore e OCI File Storage não estão nos emuladores; o EFS da AWS provou o plano de controle. |
| `gcp.in-memory-cache` | Memorystore | P2 | Memorystore não está no floci-gcp. |
| `gcp.iot-message-ingestion` | Pub/Sub + partner IoT | P2 | IoT Core da AWS provou o plano de controle; Pub/Sub com parceiro e OCI IoT Platform não têm emulador. |
| `gcp.managed-api` | API Gateway | P0 | API Gateway do GCP não está no floci-gcp. |
| `gcp.managed-distributed-relational` | Spanner / AlloyDB | P2 | Cosmos DB/Azure SQL Hyperscale, Spanner/AlloyDB e Autonomous Database não são emulados; o Aurora da AWS provou o plano de controle. |
| `gcp.private-networking-endpoint` | Private Service Connect | P1 | Private Service Connect não está nas APIs do floci-gcp 0.13.0. |
| `gcp.query-on-object-storage` | BigQuery External Tables | P0 | Consulta SQL sobre arquivos no armazenamento de objetos: Synapse Serverless, tabelas externas do BigQuery e OCI Data Flow não são emulados. |
| `gcp.search-engine` | Vertex AI Search | P2 | Vertex AI Search não tem emulador. |
| `gcp.security-posture` | Security Command Center | P1 | Defender for Cloud, Security Command Center e Cloud Guard não têm emulador; o Security Hub do Floci provou habilitar e descrever. |
| `gcp.workflow-orchestration` | Workflows | P0 | Logic Apps devolve 404 no floci-az 0.17.0; Workflows (GCP) e a composição Functions + Events da OCI não são emulados como orquestrador. |
| `oci.artifact-packages` | Artifacts | P2 | Repositórios de pacotes (CodeArtifact, Azure Artifacts, Artifact Registry para pacotes, OCI Artifacts): nenhum emulador do laboratório expõe a API de pacotes. |
| `oci.asset-inventory` | Resource Search | P0 | Resource Search não está no floci-oci 0.8.0. |
| `oci.block-storage` | Block Volume | P2 | Block Volume não está no floci-oci 0.8.0. |
| `oci.budgets` | Budgets | P0 | Azure Budgets e OCI Budgets não estão nos emuladores; AWS Budgets provou o plano de controle. |
| `oci.configuration-policy` | Cloud Guard / Policies | P1 | Cloud Guard não está no floci-oci; as Governance Rules de organização não são o mesmo produto. |
| `oci.data-catalog` | Data Catalog | P1 | Purview, Dataplex e OCI Data Catalog não têm emulador; o Glue Data Catalog da AWS tem prova de plano de dados no Floci. |
| `oci.data-governance` | Data Catalog / IAM | P2 | Purview, Dataplex e OCI Data Catalog/IAM não têm emulador; a Lake Formation da AWS provou concessões no Floci. |
| `oci.file-storage` | File Storage | P1 | Azure Files, Filestore e OCI File Storage não estão nos emuladores; o EFS da AWS provou o plano de controle. |
| `oci.iot-message-ingestion` | IoT Platform | P2 | IoT Core da AWS provou o plano de controle; Pub/Sub com parceiro e OCI IoT Platform não têm emulador. |
| `oci.managed-distributed-relational` | Autonomous Database | P2 | Cosmos DB/Azure SQL Hyperscale, Spanner/AlloyDB e Autonomous Database não são emulados; o Aurora da AWS provou o plano de controle. |
| `oci.query-on-object-storage` | Data Flow/SQL | P0 | Consulta SQL sobre arquivos no armazenamento de objetos: Synapse Serverless, tabelas externas do BigQuery e OCI Data Flow não são emulados. |
| `oci.scheduler` | OCI Events/Functions | P1 | Agendamento por Events + Functions exigiria invocar funções, que o floci-oci só faz com o sidecar Fn Project (Docker). |
| `oci.search-engine` | OCI Search with OpenSearch | P2 | OCI Search with OpenSearch não está no floci-oci. |
| `oci.security-posture` | Cloud Guard | P1 | Defender for Cloud, Security Command Center e Cloud Guard não têm emulador; o Security Hub do Floci provou habilitar e descrever. |
| `oci.warehouse` | Autonomous Data Warehouse | P0 | Synapse e Autonomous Data Warehouse não têm emulador; o BigQuery do floci-gcp provou linhas gravadas e lidas (o SQL exige o socket). |
| `oci.workflow-orchestration` | OCI Functions + Events | P0 | Logic Apps devolve 404 no floci-az 0.17.0; Workflows (GCP) e a composição Functions + Events da OCI não são emulados como orquestrador. |

### NO_CORRESPONDENCE (4)

Há algo parecido no emulador, mas não é este produto; dar crédito seria transferir prova entre serviços diferentes. Destravaria: um ciclo que exercite o próprio produto.

| Serviço | Nome | Faixa | Razão |
|---|---|---|---|
| `azure.application-identity` | Microsoft Entra External ID | P1 | O floci-az emula o Entra ID (tokens RS256 provados), não os fluxos de usuário do Entra External ID. |
| `gcp.resource-management` | Cloud Resource Manager | P1 | O floci-gcp só lê o projeto fixo (GET); criar e apagar projetos ou pastas não existe, então não há ciclo. |
| `oci.application-identity` | Identity Domains | P1 | O README do floci-oci lista Identity Domains como não implementado; o IAM clássico tem prova própria. |
| `oci.managed-container-jobs` | Container Instances | P1 | O catálogo aponta Container Instances, já provado como runtime; execução até o fim como job exige o contêiner real. |

### MANAGED_AI_PAID (8)

Serviço gerenciado de modelos ou agentes: depende de modelos hospedados, créditos ou trial. Destravaria: nada dentro do custo zero; um LLM local seria equivalente, não o serviço.

| Serviço | Nome | Faixa | Razão |
|---|---|---|---|
| `aws.ai-workflow---agents` | Bedrock Agents / AgentCore | P2 | Agentes gerenciados sobre modelos hospedados; o projeto tem RAG e agente locais (pr24), mas são equivalentes, não o serviço. |
| `aws.foundation-models` | Bedrock | P1 | Bedrock, Foundry Models, Vertex AI e OCI Generative AI servem modelos hospedados; não há emulador gratuito e o orçamento é R$ 0. |
| `azure.ai-workflow---agents` | Microsoft Foundry Agent Service | P2 | Agentes gerenciados sobre modelos hospedados; o projeto tem RAG e agente locais (pr24), mas são equivalentes, não o serviço. |
| `azure.foundation-models` | Microsoft Foundry Models | P1 | Bedrock, Foundry Models, Vertex AI e OCI Generative AI servem modelos hospedados; não há emulador gratuito e o orçamento é R$ 0. |
| `gcp.ai-workflow---agents` | Gemini Enterprise Agent Platform | P2 | Agentes gerenciados sobre modelos hospedados; o projeto tem RAG e agente locais (pr24), mas são equivalentes, não o serviço. |
| `gcp.foundation-models` | Gemini / Vertex AI | P1 | Bedrock, Foundry Models, Vertex AI e OCI Generative AI servem modelos hospedados; não há emulador gratuito e o orçamento é R$ 0. |
| `oci.ai-workflow---agents` | OCI Generative AI Agents | P2 | Agentes gerenciados sobre modelos hospedados; o projeto tem RAG e agente locais (pr24), mas são equivalentes, não o serviço. |
| `oci.foundation-models` | Generative AI | P1 | Bedrock, Foundry Models, Vertex AI e OCI Generative AI servem modelos hospedados; não há emulador gratuito e o orçamento é R$ 0. |

### EDGE_NETWORK (6)

Serviço de borda (CDN ou WAF) que só faz sentido na rede do provedor. Destravaria: nuvem real; o HAProxy local filtra Host, mas isso não é um WAF.

| Serviço | Nome | Faixa | Razão |
|---|---|---|---|
| `azure.cdn` | Azure Front Door | P1 | CDN depende da rede de borda do provedor; o CloudFront do Floci provou o plano de controle, os outros três não têm emulador. |
| `azure.web-firewall` | Azure WAF | P1 | WAF gerenciado; o AWS WAF do Floci provou regras guardadas (plano de controle). Azure WAF, Cloud Armor e OCI WAF não têm emulador. |
| `gcp.cdn` | Cloud CDN | P1 | CDN depende da rede de borda do provedor; o CloudFront do Floci provou o plano de controle, os outros três não têm emulador. |
| `gcp.web-firewall` | Cloud Armor | P1 | WAF gerenciado; o AWS WAF do Floci provou regras guardadas (plano de controle). Azure WAF, Cloud Armor e OCI WAF não têm emulador. |
| `oci.cdn` | CDN | P1 | CDN depende da rede de borda do provedor; o CloudFront do Floci provou o plano de controle, os outros três não têm emulador. |
| `oci.web-firewall` | Web Application Firewall | P1 | WAF gerenciado; o AWS WAF do Floci provou regras guardadas (plano de controle). Azure WAF, Cloud Armor e OCI WAF não têm emulador. |
