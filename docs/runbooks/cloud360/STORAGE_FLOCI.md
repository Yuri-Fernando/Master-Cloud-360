# PR-02 · S3 e Blob no Floci

O laboratório de storage usa `floci/floci:2.4.0` para S3 e
`floci/floci-az:0.17.0` para Azure Blob. Os perfis são selecionáveis
individualmente. A execução padrão passa pelos dois em sequência.

## Executar em Windows

Pré-requisitos: Python 3.10, Docker Desktop com engine Linux, Docker Compose
e as imagens públicas listadas acima.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r cloud360/requirements-storage.txt
.\.venv\Scripts\python.exe -m cloud360.sandbox --provider both --pull
py -3.10 -S -m unittest discover -s cloud360/tests -v
```

Em Linux, crie o ambiente com `python3.10 -m venv .venv` e use
`.venv/bin/python`. Use `--provider aws` ou `--provider azure` para um
único emulador. Omita `--pull` para trabalhar somente com imagens já presentes.

## O que é verificado

Cada execução inicia um projeto Compose próprio, usando bridge dedicada,
armazenamento em memória e uma porta efêmera em `127.0.0.1`. O runner só
aceita sockets Docker locais. O SDK aponta para a origem do próprio run,
sem proxy e com credenciais sintéticas. Os containers não recebem
credenciais do host ou acesso ao Docker socket.

A jornada cria um bucket/container, enumera o recurso, faz upload e listagem
de um objeto sintético, confere o SHA-256 do download, apaga o objeto e o
recurso e confirma a ausência dos dois. O teardown verifica se ficaram
containers, redes ou volumes rotulados com o projeto do run.

As evidências ficam em `_private/cloud360/evidence/pr02/`. O
[índice versionado](../../evidence/cloud360/index.json) resume os resultados.
O escopo desta prova é o data plane de storage. Terraform, EKS, ARM, ADLS,
versionamento, permissões e demais serviços dependem de testes próprios.

Se o engine estiver indisponível, execute `docker desktop status` e
`docker --context desktop-linux version --format '{{.Server.Os}} {{.Server.Version}}'`. Enquanto o
contexto não reportar um servidor `linux`, o runner registra `BLOCKED`. Erros após o
startup ficam como `FAILED` e preservam as etapas que chegaram a executar.

Fontes do upstream para configuração de storage e versão Azure.
[Floci Azure 0.17.0](https://github.com/floci-io/floci-az/releases/tag/0.17.0)
