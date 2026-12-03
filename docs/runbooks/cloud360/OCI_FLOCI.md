# PR-20 · Floci OCI como quarto provedor

O OCI entra no mesmo fluxo de sandbox, storage, inventário, catálogo e dashboard
dos outros três provedores. Custo em nuvem real: R$ 0. Nenhuma conta Oracle é usada.

## Configuração

- Imagem `floci/floci-oci:0.8.0` (MIT), publicada só em `127.0.0.1`.
- Armazenamento em memória (`FLOCI_OCI_STORAGE_MODE=memory`).
- O container **não recebe o socket do Docker**. Os serviços que o Floci OCI
  executaria em containers ficam em modo mock: Streaming, Functions, Artifacts,
  OKE, Container Instances, Compute, PostgreSQL, MySQL, Autonomous Database,
  Cache e Load Balancer. Os serviços usados aqui (Identity, Object Storage e
  Queue) rodam dentro do processo do emulador.
- Requisições sem assinatura caem na tenancy local padrão do emulador. Como a
  documentação do Floci OCI informa, ele lê a assinatura mas nunca a verifica.
  Por isso a prova não gera nem guarda chave de API.

Serviço no sandbox: `cloud360/compose/storage.yml` (perfil `oci`). Serviço no lab:
`cloud360/labs/compose.yml` (perfil `floci-oci`, porta `127.0.0.1:14599`).

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_oci_queue cloud360.tests.test_catalog_inventory
py -3.10 -B -m cloud360.sandbox --provider oci              # storage + queue
py -3.10 -B -m cloud360.sandbox --provider oci --inventory  # com observações de inventário
py -3.10 -B -m tools.lab up floci-oci                       # emulador avulso para exploração
```

## O que é verificado

| Fluxo | Passos |
| --- | --- |
| Object Storage | Namespace, criar bucket, listar, enviar o objeto de fixture, listar objetos, baixar e comparar SHA-256, apagar objeto e bucket, confirmar remoção |
| Queue | Criar fila com visibilidade de 1 s e DLQ após 2 entregas (work request), listar, enviar, receber e comparar SHA-256, apagar e confirmar que não há reentrega. Depois, uma mensagem recebida 2 vezes sem `delete` sai da fila e aparece na DLQ (`GetStats`). Por fim, a fila é apagada e a remoção é confirmada |
| Inventário | Buckets observados antes, durante (com leitura repetida estável) e depois, com diff |
| Teardown | Projeto Compose sem containers, redes ou volumes no final |

## Integração

- **Catálogo:** `oci.object-storage` (CLOUD-001) e `oci.queue` (CLOUD-013) passam
  a `DATA_PLANE_VERIFIED_LOCAL` a partir da evidência indexada em
  `pr02.storage_runs`. O catálogo tem agora 6 serviços verificados.
- **Dashboard e MCP:** `/api/v1/inventory?provider=oci` e a ferramenta
  `cloud360_inventory` leem a rodada indexada em `pr04.inventory_runs`.
- **Registro:** módulos `sandbox`, `provider_storage` e `inventory` incluem o
  OCI. O módulo novo `provider_queue_oci` cobre a fila.

## Resultado

Commit `f3f2302`, árvore limpa:
- storage + queue `cloud360-pr02-oci-57786f2e7c03`: 32 verificações, 21 operações;
- inventário `cloud360-pr04-oci-ce912ef1fe58`.

As duas rodadas terminaram em `DATA_PLANE_VERIFIED_LOCAL`, com teardown verificado.

## Limites

- Os serviços em mock não foram exercitados. Ligá-los exigiria dar ao
  emulador o socket do Docker, a mesma decisão pendente do Lab A
  ([runbook](SERVERLESS_LAB_A.md#bloqueios-registrados)).
- A fila do emulador não implementa consumer groups. A semântica de DLQ foi
  verificada só no emulador e não substitui um teste no OCI real.
