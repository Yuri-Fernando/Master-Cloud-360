# PR-19 · Lab A serverless

Um único núcleo de scoring atrás de três formas de serverless: AWS Lambda,
Google Cloud Run e Azure Functions. Custo em nuvem real: R$ 0. Nada aqui usa
credencial cloud.

## Peças

| Peça | Arquivo | Papel |
| --- | --- | --- |
| Núcleo | `cloud360/serverless/scoring_core.py` | Scorecard sintético `lab-scorecard-1.0.0`, validação e `predict(method, body)`. Só stdlib. O workload do PR-15 importa daqui |
| Adaptadores | `cloud360/serverless/adapters.py` | `lambda_handler` (API Gateway HTTP API 2.0), `azure_main` (forma do HTTP trigger), `serve` (contrato Cloud Run) |
| Prova | `cloud360/serverless_proof.py` | 21 verificações, com plano de controle, execução, paridade e teardown |
| Testes | `cloud360/tests/test_serverless.py` | Adaptadores em processo, zip determinístico, imports só da stdlib, endurecimento dos containers |

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_serverless
py -3.10 -B -m cloud360.serverless_proof
```

Imagens usadas, já presentes no cache local: `public.ecr.aws/lambda/python:3.11`
e `python:3.10-slim`. O Floci AWS sobe e desce sozinho.

## O que a prova cobre

**Plano de controle no Floci AWS 2.4.0.** Cria a função `python3.11` a partir
de um zip determinístico e publica a versão 1, com o alias `live` apontando
para ela. Em seguida muda a configuração e publica a versão 2, move o alias
para a 2 e volta para a 1 (rollback). Por fim, a configuração da versão 1
continua com `CLOUD360_RELEASE=1`, a concorrência reservada fica em 2 e a
função é apagada.

**Execução no runtime oficial do Lambda.** O mesmo pacote roda na imagem
`public.ecr.aws/lambda/python:3.11` pelo Runtime Interface Emulator, com
timeout de 3 s e 256 MiB. Respostas verificadas: 200 com contrato
`scoring_result.v1`, 400 para registros inválidos, 405 para GET, 413 para
corpo grande e 400 para base64 inválido.

**Contrato Cloud Run.** O mesmo código roda em `python:3.10-slim` como usuário
sem privilégio, escutando em `$PORT`. A prova confere predição, `/healthz`,
405, 400 e 404, e depois um SIGTERM com `docker stop`: o processo termina o
que está em andamento, escreve `graceful shutdown` e sai com código 0.

**Paridade.** A saída do núcleo, do runtime Lambda, do container Cloud Run e
do adaptador Azure é byte a byte igual.

**Endurecimento.** Os dois containers rodam com rootfs somente leitura,
`/tmp` em tmpfs, `--cap-drop ALL`, `no-new-privileges`, 256 MiB e limite de
processos. Eles publicam só em `127.0.0.1`. A prova verifica no
`docker inspect` que nenhum container recebeu o socket do Docker.

## Resultado

19 PASS e 2 SKIP em `71dbf6d`, árvore limpa (run `c0436074052d`). No runtime
Lambda local, a primeira chamada levou 240 ms e as 20 seguintes tiveram
mediana de 3,7 ms. Esses tempos são desta máquina e não representam cold
start na AWS.

## Bloqueios registrados

| Item | Estado | Motivo |
| --- | --- | --- |
| Invocar a função pelo Floci | `BLOCKED_BY_AUTHORIZATION` | O Floci executa funções criando containers pelo socket do Docker. Montar `/var/run/docker.sock` no emulador daria a ele controle do Docker do host. A decisão fica com o dono do projeto |
| Host do Azure Functions | Não executado | O host não roda neste lab. Pela matriz de capacidades, a execução no Floci Azure também passa por Docker. Só a forma do adaptador é testada |

Se o socket for autorizado, a mudança é montar o socket no serviço
`floci-aws` do Compose e trocar o SKIP de `floci_invoke` por uma verificação
de paridade com as outras saídas.
