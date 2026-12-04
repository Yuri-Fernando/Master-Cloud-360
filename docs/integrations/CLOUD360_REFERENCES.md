# Referências do megaprompt · licença, consumidor e decisão de clone

Gerado por `tools/references.py render` a partir de `ecosystem/references.json`; não edite à mão.
Coleta em 2026-12-03. Nenhum repositório foi clonado, atualizado ou movido nesta etapa.

## Método

URLs github.com do megaprompt; licença pela detecção do GitHub (gh api, somente leitura); licenças não classificadas lidas à mão; presença no pool pelos remotes dos clones listados nos cards do JARVIS; uso no lab pelas imagens fixadas no compose e pelos imports dos módulos.

A licença é uma triagem. Antes de copiar código de terceiros para o repositório, leia o arquivo de licença no
commit que for usado.

## Resumo

- 86 repositórios citados: 13 próprios e 73 de terceiros.
- Usados pelo lab (imagem ou pacote com versão fixada): 12.
- Presentes no pool do JARVIS: 9; no workspace de contingência: 21.
- Por licença: COPYLEFT_REDE 6, NÃO_RESOLVIDO 1, PERMISSIVA 60, PRÓPRIO 4, PRÓPRIO_SEM_LICENÇA 9, REVISAR 3, SEM_LICENÇA 3.

## Pontos de atenção

- `alibaba/clusterdata` (NONE): sem licença: somente leitura; não copiar código.
- `awslabs/distributed-load-testing-on-aws` (Apache-2.0): arquivo LICENSE.txt é Apache 2.0; repositório movido para aws-solutions.
- `Dubbern/Jarvis` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `FinOps-Open-Cost-and-Usage-Spec/FOCUS_Spec` (CC-BY-4.0 (especificação)): revisar o texto da licença; licença de uso do documento; o lab só segue as colunas.
- `grafana/grafana` (AGPL-3.0): AGPL: o lab roda a imagem publicada, sem modificar; as obrigações da licença entram ao modificar e oferecer como serviço em rede.
- `grafana/k6` (AGPL-3.0): AGPL: o lab roda a imagem publicada, sem modificar; as obrigações da licença entram ao modificar e oferecer como serviço em rede.
- `grafana/loki` (AGPL-3.0): AGPL: o lab roda a imagem publicada, sem modificar; as obrigações da licença entram ao modificar e oferecer como serviço em rede.
- `grafana/tempo` (AGPL-3.0): AGPL: o lab roda a imagem publicada, sem modificar; as obrigações da licença entram ao modificar e oferecer como serviço em rede.
- `kenerry-serain/dvn-workshop-maio` (NONE): sem licença: somente leitura; não copiar código.
- `kenerry-serain/eks-express-iac` (NONE): sem licença: somente leitura; não copiar código.
- `logpai/loghub` (Uso acadêmico): revisar o texto da licença; datasets livres para pesquisa ou trabalho acadêmico, com citação do repositório.
- `metabase/metabase` (AGPL-3.0 + comercial): AGPL: o lab roda a imagem publicada, sem modificar; as obrigações da licença entram ao modificar e oferecer como serviço em rede; AGPL fora de enterprise/, licença comercial dentro.
- `modelcontextprotocol/servers` (MIT → Apache-2.0): revisar o texto da licença; em transição de MIT para Apache-2.0.
- `onnx/onnxruntime` (NÃO RESOLVIDO): não resolvido; a URL do megaprompt não existe; o projeto público é publicado pela Microsoft.
- `river-ml/river` (BSD-3-Clause): a URL do megaprompt não existe; o projeto está em online-ml/river.
- `turbot/steampipe` (AGPL-3.0): AGPL: o lab roda a imagem publicada, sem modificar; as obrigações da licença entram ao modificar e oferecer como serviço em rede.
- `Yuri-Fernando/Argus` (MIT): arquivo LICENSE é MIT; o GitHub não classifica.
- `Yuri-Fernando/Churn_intelligence` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `Yuri-Fernando/Credit-Score-Predictor---AWS-Streamlit` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `Yuri-Fernando/IA_Agentica` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `Yuri-Fernando/OmniMind_AI_OS` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `Yuri-Fernando/Projetos_Pessoais` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `Yuri-Fernando/RetentIQ` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `Yuri-Fernando/RiskCredit` (NONE): repositório próprio sem licença declarada: decisão do dono.
- `Yuri-Fernando/ThemisAI` (NONE): repositório próprio sem licença declarada: decisão do dono.

## Repositórios

| Repositório | Seção do megaprompt | Licença | Classe | Uso no lab | Módulos consumidores | Pool JARVIS | Decisão |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [alibaba/clusterdata](https://github.com/alibaba/clusterdata) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | NONE | SEM_LICENÇA | — | — | — | não clonar: sem licença, somente leitura no GitHub; não copiar código |
| [apache/jmeter](https://github.com/apache/jmeter) | 19. Testes de carga, escalabilidade e capacity planning | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [apache/superset](https://github.com/apache/superset) | 9. Quick Sight, Amazon Quick Suite e ecossistema de BI | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [aquasecurity/trivy](https://github.com/aquasecurity/trivy) | 23. FinOps, segurança e produção responsável | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [argoproj/argo-rollouts](https://github.com/argoproj/argo-rollouts) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [argoproj/argo-workflows](https://github.com/argoproj/argo-workflows) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [aws/aws-emulator](https://github.com/aws/aws-emulator) | 6. Expansão do ecossistema Floci e repositórios open source | CC0-1.0 | PERMISSIVA | — | — | workspace de contingência | não clonar de novo: já existe localmente |
| [awslabs/distributed-load-testing-on-aws](https://github.com/awslabs/distributed-load-testing-on-aws) | 19. Testes de carga, escalabilidade e capacity planning | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [awslabs/mcp](https://github.com/awslabs/mcp) | 24. Preparação futura para MCP — ponto de parada obrigatório | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [Azure/azure-functions-core-tools](https://github.com/Azure/azure-functions-core-tools) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [Azure/azure-mcp](https://github.com/Azure/azure-mcp) | 24. Preparação futura para MCP — ponto de parada obrigatório | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [Azure/Azure-Resource-Manager-MCP](https://github.com/Azure/Azure-Resource-Manager-MCP) | 24. Preparação futura para MCP — ponto de parada obrigatório | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [Azure/Azurite](https://github.com/Azure/Azurite) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [bentoml/BentoML](https://github.com/bentoml/BentoML) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [bridgecrewio/checkov](https://github.com/bridgecrewio/checkov) | 23. FinOps, segurança e produção responsável | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [chaos-mesh/chaos-mesh](https://github.com/chaos-mesh/chaos-mesh) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [cloud-custodian/cloud-custodian](https://github.com/cloud-custodian/cloud-custodian) | 23. FinOps, segurança e produção responsável | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [cloudquery/cloudquery](https://github.com/cloudquery/cloudquery) | 24. Preparação futura para MCP — ponto de parada obrigatório | MPL-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [Dubbern/Jarvis](https://github.com/Dubbern/Jarvis) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | — | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [duckdb/duckdb](https://github.com/duckdb/duckdb) | 9. Quick Sight, Amazon Quick Suite e ecossistema de BI | MIT | PERMISSIVA | pacote Python duckdb | incremental_sql | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [evidence-dev/evidence](https://github.com/evidence-dev/evidence) | 9. Quick Sight, Amazon Quick Suite e ecossistema de BI | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [evidentlyai/evidently](https://github.com/evidentlyai/evidently) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [facebook/prophet](https://github.com/facebook/prophet) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [feast-dev/feast](https://github.com/feast-dev/feast) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [FinOps-Open-Cost-and-Usage-Spec/FOCUS_Spec](https://github.com/FinOps-Open-Cost-and-Usage-Spec/FOCUS_Spec) | 23. FinOps, segurança e produção responsável | CC-BY-4.0 (especificação) | REVISAR | especificação seguida pelo módulo | finops_lab | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [firebase/firebase-tools](https://github.com/firebase/firebase-tools) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [floci-io/floci](https://github.com/floci-io/floci) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | imagem floci/floci:2.4.0 | iac_postgres, inventory, provider_storage, sandbox, serverless_lab | floci | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [floci-io/floci-az](https://github.com/floci-io/floci-az) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | imagem floci/floci-az:0.17.0 | provider_storage, sandbox | workspace de contingência | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [floci-io/floci-cli](https://github.com/floci-io/floci-cli) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | — | — | workspace de contingência | não clonar de novo: já existe localmente |
| [floci-io/floci-gcp](https://github.com/floci-io/floci-gcp) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | imagem floci/floci-gcp:0.13.0 | customer_activity, provider_pubsub, provider_storage, sandbox | workspace de contingência | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [floci-io/floci-oci](https://github.com/floci-io/floci-oci) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | imagem floci/floci-oci:0.8.0 | provider_queue_oci, provider_storage, sandbox | workspace de contingência | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [floci-io/floci-ui](https://github.com/floci-io/floci-ui) | 6. Expansão do ecossistema Floci e repositórios open source | MIT | PERMISSIVA | — | — | workspace de contingência | não clonar de novo: já existe localmente |
| [fsouza/fake-gcs-server](https://github.com/fsouza/fake-gcs-server) | 6. Expansão do ecossistema Floci e repositórios open source | BSD-2-Clause | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [gitleaks/gitleaks](https://github.com/gitleaks/gitleaks) | 23. FinOps, segurança e produção responsável | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [google/mcp](https://github.com/google/mcp) | 24. Preparação futura para MCP — ponto de parada obrigatório | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [GoogleCloudPlatform/functions-framework-python](https://github.com/GoogleCloudPlatform/functions-framework-python) | 6. Expansão do ecossistema Floci e repositórios open source | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [grafana/grafana](https://github.com/grafana/grafana) | 9. Quick Sight, Amazon Quick Suite e ecossistema de BI | AGPL-3.0 | COPYLEFT_REDE | imagem grafana/grafana:12.4.16 | bi_lab, observability_stack | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [grafana/k6](https://github.com/grafana/k6) | 19. Testes de carga, escalabilidade e capacity planning | AGPL-3.0 | COPYLEFT_REDE | imagem grafana/k6:1.8.3 | finops_lab, load_balancer_lab, loadgen, multi_tenant_lab | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [grafana/k6-operator](https://github.com/grafana/k6-operator) | 19. Testes de carga, escalabilidade e capacity planning | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [grafana/loki](https://github.com/grafana/loki) | 20. Observabilidade, SRE e engenharia de confiabilidade | AGPL-3.0 | COPYLEFT_REDE | imagem grafana/loki:3.7.11 | observability_stack | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [grafana/tempo](https://github.com/grafana/tempo) | 20. Observabilidade, SRE e engenharia de confiabilidade | AGPL-3.0 | COPYLEFT_REDE | — | — | — | não clonar agora: referência para a fase que a usar |
| [hashicorp/terraform-mcp-server](https://github.com/hashicorp/terraform-mcp-server) | 24. Preparação futura para MCP — ponto de parada obrigatório | MPL-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [kedacore/keda](https://github.com/kedacore/keda) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [kenerry-serain/dvn-workshop-maio](https://github.com/kenerry-serain/dvn-workshop-maio) | 4. Auditoria completa do trabalho já realizado | NONE | SEM_LICENÇA | — | — | workspace de contingência | não clonar de novo: já existe localmente |
| [kenerry-serain/eks-express-iac](https://github.com/kenerry-serain/eks-express-iac) | 4. Auditoria completa do trabalho já realizado | NONE | SEM_LICENÇA | — | — | workspace de contingência | não clonar de novo: já existe localmente |
| [kserve/kserve](https://github.com/kserve/kserve) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [kyverno/kyverno](https://github.com/kyverno/kyverno) | 23. FinOps, segurança e produção responsável | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [litmuschaos/litmus](https://github.com/litmuschaos/litmus) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [locustio/locust](https://github.com/locustio/locust) | 19. Testes de carga, escalabilidade e capacity planning | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [logpai/loghub](https://github.com/logpai/loghub) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | Uso acadêmico | REVISAR | — | — | — | não clonar agora: referência para a fase que a usar |
| [metabase/metabase](https://github.com/metabase/metabase) | 9. Quick Sight, Amazon Quick Suite e ecossistema de BI | AGPL-3.0 + comercial | COPYLEFT_REDE | — | — | — | não clonar agora: referência para a fase que a usar |
| [mlflow/mlflow](https://github.com/mlflow/mlflow) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [modelcontextprotocol/servers](https://github.com/modelcontextprotocol/servers) | 24. Preparação futura para MCP — ponto de parada obrigatório | MIT → Apache-2.0 | REVISAR | — | — | — | não clonar agora: referência para a fase que a usar |
| [Nixtla/neuralforecast](https://github.com/Nixtla/neuralforecast) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [Nixtla/statsforecast](https://github.com/Nixtla/statsforecast) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [ollama/ollama](https://github.com/ollama/ollama) | 18. MLOps e LLMOps de produção | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [onnx/onnxruntime](https://github.com/onnx/onnxruntime) | 18. MLOps e LLMOps de produção | NÃO RESOLVIDO | NÃO_RESOLVIDO | — | — | — | não clonar agora: referência para a fase que a usar |
| [open-policy-agent/opa](https://github.com/open-policy-agent/opa) | 23. FinOps, segurança e produção responsável | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [open-telemetry/opentelemetry-collector](https://github.com/open-telemetry/opentelemetry-collector) | 20. Observabilidade, SRE e engenharia de confiabilidade | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [open-telemetry/opentelemetry-demo](https://github.com/open-telemetry/opentelemetry-demo) | 20. Observabilidade, SRE e engenharia de confiabilidade | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [opencost/opencost](https://github.com/opencost/opencost) | 20. Observabilidade, SRE e engenharia de confiabilidade | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [pmaojo/floci-mcp-unofficial](https://github.com/pmaojo/floci-mcp-unofficial) | 24. Preparação futura para MCP — ponto de parada obrigatório | MIT | PERMISSIVA | — | — | workspace de contingência | não clonar de novo: já existe localmente |
| [prometheus-operator/kube-prometheus](https://github.com/prometheus-operator/kube-prometheus) | 20. Observabilidade, SRE e engenharia de confiabilidade | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [prometheus/alertmanager](https://github.com/prometheus/alertmanager) | 20. Observabilidade, SRE e engenharia de confiabilidade | Apache-2.0 | PERMISSIVA | imagem prom/alertmanager:v0.35.1 | observability_stack | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [prometheus/prometheus](https://github.com/prometheus/prometheus) | 20. Observabilidade, SRE e engenharia de confiabilidade | Apache-2.0 | PERMISSIVA | imagem prom/prometheus:v3.5.5 | aiops, observability_stack | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [rakyll/hey](https://github.com/rakyll/hey) | 19. Testes de carga, escalabilidade e capacity planning | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [river-ml/river](https://github.com/river-ml/river) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | BSD-3-Clause | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [robusta-dev/holmesgpt](https://github.com/robusta-dev/holmesgpt) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [robusta-dev/krr](https://github.com/robusta-dev/krr) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [robusta-dev/robusta](https://github.com/robusta-dev/robusta) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | MIT | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [scikit-learn/scikit-learn](https://github.com/scikit-learn/scikit-learn) | 21. AIOps — agente inteligente de previsão, diagnóstico e correção | BSD-3-Clause | PERMISSIVA | pacote Python sklearn | aiops | — | não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada |
| [turbot/steampipe](https://github.com/turbot/steampipe) | 24. Preparação futura para MCP — ponto de parada obrigatório | AGPL-3.0 | COPYLEFT_REDE | — | — | — | não clonar agora: referência para a fase que a usar |
| [turbot/steampipe-mcp](https://github.com/turbot/steampipe-mcp) | 24. Preparação futura para MCP — ponto de parada obrigatório | Apache-2.0 | PERMISSIVA | — | — | workspace de contingência | não clonar de novo: já existe localmente |
| [vllm-project/vllm](https://github.com/vllm-project/vllm) | 18. MLOps e LLMOps de produção | Apache-2.0 | PERMISSIVA | — | — | — | não clonar agora: referência para a fase que a usar |
| [Yuri-Fernando/Argus](https://github.com/Yuri-Fernando/Argus) | 4. Auditoria completa do trabalho já realizado | MIT | PRÓPRIO | — | — | argusai | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/AWS-Project](https://github.com/Yuri-Fernando/AWS-Project) | 4. Auditoria completa do trabalho já realizado | MIT | PRÓPRIO | — | — | aws-project | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/Churn_intelligence](https://github.com/Yuri-Fernando/Churn_intelligence) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | comportamento-e-churn | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/Credit-Score-Predictor---AWS-Streamlit](https://github.com/Yuri-Fernando/Credit-Score-Predictor---AWS-Streamlit) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | meu-projeto-aws | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/Enterprise-Automation](https://github.com/Yuri-Fernando/Enterprise-Automation) | 4. Auditoria completa do trabalho já realizado | MIT | PRÓPRIO | — | — | — | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/enterprise-cloud-automation-platform](https://github.com/Yuri-Fernando/enterprise-cloud-automation-platform) | 4. Auditoria completa do trabalho já realizado | MIT | PRÓPRIO | — | — | aws-project, enterprise-cloud-automation-platform | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/IA_Agentica](https://github.com/Yuri-Fernando/IA_Agentica) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | workspace de contingência | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/OmniMind_AI_OS](https://github.com/Yuri-Fernando/OmniMind_AI_OS) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | agente-aios | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/Projetos_Pessoais](https://github.com/Yuri-Fernando/Projetos_Pessoais) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | workspace de contingência | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/RetentIQ](https://github.com/Yuri-Fernando/RetentIQ) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | retentiq | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/RiskCredit](https://github.com/Yuri-Fernando/RiskCredit) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | risco-de-credito | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
| [Yuri-Fernando/ThemisAI](https://github.com/Yuri-Fernando/ThemisAI) | 4. Auditoria completa do trabalho já realizado | NONE | PRÓPRIO_SEM_LICENÇA | — | — | — | repositório próprio; consumido por referência e pin (ecosystem/repos.json) |
