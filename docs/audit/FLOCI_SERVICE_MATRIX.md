# Matriz Floci · Storage

| Provedor | Runtime | Criação e listagem | Upload e download SHA-256 | Exclusão e ausência | Estado |
| --- | --- | --- | --- | --- | --- |
| aws | `floci/floci:2.4.0` | PASS | PASS | PASS | DATA_PLANE_VERIFIED_LOCAL |
| azure | `floci/floci-az:0.17.0` | PASS | PASS | PASS | DATA_PLANE_VERIFIED_LOCAL |
| gcp | `floci/floci-gcp:0.13.0` | PASS | PASS | PASS | DATA_PLANE_VERIFIED_LOCAL |

O escopo cobre S3, Azure Blob e GCS via SDK, emuladores locais e fixture sintético.
ARM, ADLS, versionamento, políticas e outros serviços permanecem sem teste nesta matriz. Consulte os digests e artefatos no
[índice de evidências](../evidence/cloud360/index.json).

## Pub/Sub no Floci GCP

| Runtime | Tópico e assinatura | Publish e pull gRPC | ACK e ausência de reentrega | Exclusão confirmada |
| --- | --- | --- | --- | --- |
| `floci/floci-gcp:0.13.0` | PASS | PASS | PASS | PASS |

A jornada usa um fixture sintético e compara o SHA-256 do payload e o ID publicado.
A ausência de reentrega foi avaliada após a janela do ACK. Consulte o
[runbook GCP](../runbooks/cloud360/GCP_FLOCI.md) e o índice de evidências.
