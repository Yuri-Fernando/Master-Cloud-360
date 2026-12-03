# PR-11 · MCP local de leitura

O [perfil Cloud 360](../../../mcp/cloud360-local.mcp.json) usa Python 3.10
e inicia um servidor stdio com a revisão de protocolo `2025-06-18`.
O cliente deve iniciar o processo com o diretório de trabalho na raiz.
O perfil abre a sessão, anuncia seis ferramentas e consulta apenas
as projeções locais do dashboard e do índice. [Especificação MCP](https://modelcontextprotocol.io/specification/2025-06-18/basic/index)

| Ferramenta | Consulta |
| --- | --- |
| `cloud360_overview` | Estado do catálogo e contagem de serviços verificados |
| `cloud360_catalog` | Página de até 25 serviços com filtro opcional por provedor |
| `cloud360_inventory` | Contagens, evidência histórica e estado de teardown por provedor (AWS, Azure, GCP, OCI) e fase |
| `cloud360_evidence` | Status e verificações registradas por etapa PR-02 a PR-40 |
| `cloud360_platform` | Módulos do registro, topologia de módulos ou relatório de armazenamento |
| `cloud360_aiops` | Avaliação do AIOps ou a última prova de incidente |

Execute da raiz para testar a configuração e gravar o relatório privado.

```powershell
py -3.10 -S -m cloud360.mcp_readonly_proof
```

A prova verifica negociação, descoberta, consultas e a rejeição de
método, ferramenta ou argumento fora da interface. O SHA-256 do relatório
fica no [índice de evidências](../../evidence/cloud360/index.json). Em
3 de dezembro de 2026 a prova foi atualizada para as seis ferramentas e o
inventário OCI (`3758ce8`, chave `pr11.rerun_2026_12_03`): até então ela
ainda esperava as quatro ferramentas anteriores ao PR-15. A
consulta de evidência resume o índice. O inventário usa a verificação
de hash do dashboard e entrega contagens. A prova cobre o cliente stdio
do laboratório. OmniMind e perfis AWS históricos ficam fora desta etapa.
