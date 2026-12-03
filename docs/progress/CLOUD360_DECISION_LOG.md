# Decisões Cloud 360

| Data | Decisão | Motivo |
| --- | --- | --- |
| 2026-11-23 | Inspecionar anexos como dados, guardar metadados e decisões completas em área ignorada e versionar um resumo de proveniência | O histórico pode ser retomado sem publicar o corpus ou caminhos privados. |
| 2026-11-23 | Reconciliar o manifesto recebido por SHA-256 | Nomes iguais podem conter versões diferentes. Cópias com o mesmo SHA contam uma vez na análise. |
| 2026-11-23 | Adotar workspace Jarvis isolado no diretório ignorado do checkout | A implantação privada não foi identificada nos locais verificados. O checkout oferece um destino persistente dentro da área de trabalho. |
| 2026-11-23 | Registrar projetos autorais existentes por referência, SHA observado e pin do manifesto | Evita duplicar fontes e mantém explícito quando um checkout diverge do pin. |
| 2026-11-23 | Fixar referências Floci por commit e preservar a imagem AWS 2.4.0 | Atualizações do upstream não equivalem a troca do runtime validado. |
| 2026-11-23 | Validar isoladamente a baseline e deixar o smoke Azure para PR-02 | O daemon Docker Linux estava indisponível durante F0. |
| 2026-11-24 | Concentrar anexos em inbox local datado e manter índice em docs | Os anexos mantêm seus bytes e proveniência. A raiz passa a destacar os pontos de entrada. |
| 2026-11-24 | Testar S3 e Blob em projetos Compose efêmeros com SDKs oficiais e porta loopback | Cada execução tem sua própria rede e armazenamento em memória. O runner verifica o teardown e registra digest e SHA-256 do fixture. |
| 2026-11-24 | Adicionar GCP como perfil selecionável sem incluir na opção `both` | Os consumidores anteriores continuam com AWS e Azure. A prova GCP usa SDKs opcionais e um único runtime por execução. |
| 2026-11-24 | Usar GCS REST e Pub/Sub gRPC com o mesmo endpoint efêmero | Os dois transportes apontam para loopback. GCS usa credenciais anônimas e Pub/Sub usa um canal local sem proxy. |
| 2026-11-24 | Usar `/_floci-gcp/health` para 0.13.0 | A imagem testada devolve 404 na rota genérica. A URL de download GCS é construída com a porta efêmera do próprio run. |
| 2026-11-24 | Disponibilizar v1 como prévia histórica com saída privada e exigir SHA do v2 para carga canônica | Preserva a origem, dá acesso à taxonomia e impede substituir o v2 ausente. |
| 2026-11-24 | Promover somente operações com artefato intacto e PASS local | Cada operação verificada mantém sua prova de execução. As relações revisadas ligam storage e eventos às capacidades correspondentes. |
| 2026-11-24 | Derivar inventário de listagens SDK em conexões Floci por run | Os snapshots mantêm a identidade de cada conexão e o estado durante o teste, com histórico e diff para a camada de leitura. |
| 2026-11-24 | Servir a camada de leitura e os assets estáticos pelo Python 3.10 em loopback | A interface e a API usam a mesma origem e os artefatos disponíveis no workspace local. |
| 2026-11-24 | Exibir a proveniência do catálogo e o ciclo de vida de cada snapshot | Uma execução encerrada preserva evidência histórica. A interface apresenta o motivo da indisponibilidade quando a fonte ou o artefato falta. |
| 2026-11-24 | Reutilizar InMemoryBus do RetentIQ e o helper Bronze do Argus pelos commits fixados | Os módulos auditados executam a emissão e a escrita em uma prova sintética local. SHA-256 controla cada fonte autoral executada. |
| 2026-11-24 | Confirmar entrega após a gravação no SQLite e deduplicar por tenant e evento | A reentrega após NACK é recuperável. A quarentena registra o motivo e o digest sem gravar o corpo inválido. |
| 2026-11-25 | Promover o Bronze indexado com SQLite como controle de reconciliação | O hash de entrada e os registros aceitos dão rastreabilidade da compra até os agregados. |
| 2026-11-25 | Agregar por tenant e dia UTC e armazenar valores em unidades mínimas inteiras | O recorte respeita a identidade do evento e preserva o total sem arredondamento silencioso. |
| 2026-11-25 | Ler a última execução Gold indexada em modo histórico e validar a reconciliação antes de expor métricas | A seção reutiliza o dashboard em loopback. A origem Bronze e os hashes permitem verificar a compra sintética. PyArrow é carregado sob demanda. |
| 2026-11-30 | Validar o manifesto RiskCredit com o publicador e o scorer dos pins em modo offline | O teste confere o ponteiro LATEST, o conjunto exato de arquivos, os SHA-256 e os resultados sintéticos. O status pendente do model card bloqueia a promoção. |
| 2026-11-30 | Encaminhar apenas permissões sem achados após registrar a decisão mínima | A prova retém revisão, mitigação ou bloqueio. O contrato e o log guardam contagens e IDs de política. Falha de auditoria interrompe o encaminhamento. |
| 2026-12-01 | Expor projeções fixas do catálogo, inventário e índice em um perfil stdio do Cloud 360 | A interface aceita quatro ferramentas de leitura e argumentos limitados. A saída de inventário contém contagens e os caminhos e identificadores dos recursos permanecem no workspace. |
| 2026-12-01 | Servir a demo de um snapshot SQLite temporário gerado pelo replay do Bronze | O SQL valida o Gold e filtra por tenant e cliente. A API consulta o snapshot em modo somente leitura e o relatório preserva a origem do PR-06. |
| 2026-12-02 | Registrar a referência de CDC no DuckDB enquanto o Docker Linux está indisponível | Os checksums do Gold permitem comparar a semântica depois de executar Spark/Delta com a entrada Customer360. |
| 2026-12-02 | Executar a prova PostgreSQL em cluster temporário e socket Unix privado | A prova valida os binários e operações locais sem depender do daemon Docker. O desempenho reportado corresponde ao fixture. |
| 2026-12-02 | Manter o plano mestre e a retomada do Codex na raiz | O planejamento fica acessível pelo README e pelo AGENTS. O histórico de execução, os runbooks e as provas permanecem referenciados nos caminhos existentes. |
| 2026-12-02 | Consolidar na raiz o histórico técnico de F0 a PR-14 | A linha do tempo associa entregas, testes e falhas aos commits e às evidências originais. Relatórios completos e anexos privados ficam no workspace local. |
| 2026-12-03 | Registrar cada capacidade em `cloud360/platform_modules.json` e auditar a integração por script | O adendo exige que nada fique isolado. A auditoria cruza código, testes, rotas, ferramentas MCP, evidências, catálogo e métricas, e falha quando há ligação quebrada. |
| 2026-12-03 | Subir o laboratório em perfis Compose independentes, com arquivos copiados para `D:/Claude Temp/staging/cloud360-labs` | Bind mounts a partir do Google Drive falham no Docker Desktop. Cada perfil sobe sozinho, e nada fica rodando entre provas. |
| 2026-12-03 | Expor workload e dashboard ao Prometheus por `host.docker.internal` com allowlist de Host | Os serviços continuam ligados a 127.0.0.1. O cabeçalho Host aceito é só `host.docker.internal:<porta>`. |
| 2026-12-03 | Remediação começa em `recommend_only` e só executa com aprovação explícita do operador | Ações tipadas, alvos do sandbox, idempotência e trilha de auditoria encadeada por SHA-256 seguem a regra de remediação controlada. |
| 2026-12-03 | Validar a carga pela forma interativa da Lei de Little por etapa e usar o k6 como referência em alta concorrência | O L medido pelo cliente Python excluía a espera de GIL. Etapas com N efetivo fora de ±10 % dos VUs ficam marcadas e saem do joelho. |
| 2026-12-03 | Workload com HTTP/1.1 keep-alive, backlog 128 e `perf_counter` | HTTP/1.0 esgotava portas efêmeras em TIME_WAIT, e o `monotonic` do Windows tem resolução de ~15,6 ms. |
| 2026-12-03 | Usar o pool real do JARVIS (`repository_pool` do control plane) como fonte de referências e não clonar nada novo nesta etapa | O pool já tem 212 repositórios. Clones novos acima do orçamento de 30 GB vão para `Q:/Cloud360/references`, nunca para o Drive. Duplicatas apenas reportadas. |
| 2026-12-03 | Implementar tracing em stdlib com exportação OTLP/HTTP JSON em vez de instalar o SDK OpenTelemetry | Mantém o workload sem dependência nova e no mesmo padrão da telemetria. O formato OTLP é o mesmo que o SDK enviaria, então trocar por SDK depois não muda o coletor. |
| 2026-12-03 | Amostrar traces no início e reter sempre os que terminam em erro | Limita o volume no Jaeger e garante que todo log de erro tenha trace correspondente. |
| 2026-12-03 | Provider Terraform fail-closed: endpoint loopback obrigatório sem default, credenciais literais `test`, ambiente sem `AWS_*` | Um erro de configuração não consegue alcançar a AWS real; a validação recusa antes de qualquer chamada. |
| 2026-12-03 | Ler `validationSuccessful` no JSON do Flyway em vez do exit code | O Flyway 10.10.0 com `-outputType=json` sai com 0 mesmo quando o validate falha. |
| 2026-12-03 | Aceitar no lab os achados Trivy AWS-0133, AWS-0177 e AWS-0178 | Mantêm o lab destrutível e mínimo. Ficam documentados para ligar em ambiente real; AWS-0176 foi corrigido. |
| 2026-12-03 | Gravar cada poll do Kafka numa transação SQLite e só depois confirmar o offset | Mantém at-least-once com deduplicação no inbox e evita o fsync por mensagem (~130 ms no disco de staging). |
| 2026-12-03 | Consumidor da prova com atribuição explícita de partições e offsets no grupo | Com inscrição no grupo, o membro que caiu segura partições até o session timeout e a prova vira dependente de tempo. |
| 2026-12-03 | Rodar o Spark/Delta na imagem do Argus com `--network none` | Reaproveita o ambiente fixado do Argus (Spark 3.5.3, Delta 3.2.1, JARs em cache) e garante que o job não alcança nada fora do container. |
| 2026-12-03 | Não montar o socket do Docker no Floci para executar funções; executar o pacote no runtime oficial via RIE | O socket daria ao emulador controle do Docker do host. A execução fica provada no runtime oficial, e a invocação pelo Floci aguarda autorização. |
| 2026-12-03 | Um único `scoring_core` stdlib para o workload e as funções | Evita duas cópias da fórmula; os pacotes de função não carregam dependências. |
