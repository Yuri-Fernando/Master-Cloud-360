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
