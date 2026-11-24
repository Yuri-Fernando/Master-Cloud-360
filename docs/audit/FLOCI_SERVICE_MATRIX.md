# Matriz Floci · Storage

| Provedor | Runtime | Criação e listagem | Upload e download SHA-256 | Exclusão e ausência | Estado |
| --- | --- | --- | --- | --- | --- |
| aws | `floci/floci:2.4.0` | PASS | PASS | PASS | DATA_PLANE_VERIFIED_LOCAL |
| azure | `floci/floci-az:0.17.0` | PASS | PASS | PASS | DATA_PLANE_VERIFIED_LOCAL |

O escopo cobre S3 e Azure Blob via SDK, emuladores locais e fixture sintético.
ARM, ADLS, versionamento, políticas, outros serviços e GCP permanecem sem
teste neste ciclo. Consulte os digests e artefatos no
[índice de evidências](../evidence/cloud360/index.json).
