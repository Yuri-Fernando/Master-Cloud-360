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
