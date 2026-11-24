# PR-03 · GCS e Pub/Sub no Floci GCP

O perfil `gcp` inicia `floci/floci-gcp:0.13.0` com armazenamento em
memória. O Compose cria uma bridge por execução e publica a porta HTTP
e gRPC do emulador em um endereço efêmero `127.0.0.1`. A jornada usa o
projeto sintético `floci-local`, credenciais anônimas para GCS e um canal
gRPC de loopback sem proxy para Pub/Sub. Os recursos são exclusivos do run.

## Executar em Windows

Use Python 3.10 e Docker Desktop com o engine Linux ativo. A execução
local usou Python 3.10.8 e o pacote `google-api-core` emitiu um aviso
de fim do suporte a essa versão de Python.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r cloud360/requirements-gcp.txt
.\.venv\Scripts\python.exe -m cloud360.sandbox --provider gcp --pull
py -3.10 -S -m unittest discover -s cloud360/tests -v
```

Em Linux, use `python3.10` e `.venv/bin/python`. Omita `--pull` para usar
a imagem já disponível. O modo `both` continua selecionando AWS e Azure.

## Critérios da prova

- GCS cria um bucket, lista o recurso, faz upload, enumera o objeto,
  confere o SHA-256 do download e verifica a exclusão do objeto e do bucket.
- Pub/Sub cria tópico e assinatura, publica e recebe uma mensagem,
  confere seu identificador e SHA-256 e envia o ACK. Após a janela de
  acknowledgment, outro pull deve retornar vazio. A limpeza verifica
  que a assinatura e o tópico retornam ausência.
- O runner executa as duas jornadas mesmo se a de storage falhar, e
  verifica o teardown dos containers, redes e volumes do próprio projeto.
- O relatório em `_private/cloud360/evidence/pr03/` registra etapas,
  tempos, versão e digest do emulador, SDKs, hashes e SHA do código.

O escopo desta prova cobre APIs locais de GCS e Pub/Sub com fixture
sintético. IAM, push, streaming pull, retries de aplicação, Terraform
e serviços gerenciados reais ficam fora da matriz desta etapa.
[Release Floci GCP 0.13.0](https://github.com/floci-io/floci-gcp/releases/tag/0.13.0)
