# PR-31 · SQS e DynamoDB no Floci AWS

A F4 pede os serviços por operação, e não só storage. Esta prova exercita
filas e tabelas do Floci AWS 2.4.0 pelo SDK oficial (`boto3`), com o mesmo
código que falaria com a AWS, mas preso ao loopback. Custo em nuvem real: R$ 0.

## Proteções

O cliente é criado por `cloud360/aws_data_proof.py:client`:

- `AWS_CONFIG_FILE` e `AWS_SHARED_CREDENTIALS_FILE` apontam para o arquivo
  nulo, e `AWS_PROFILE`, `AWS_DEFAULT_PROFILE`, `AWS_SESSION_TOKEN` e
  `AWS_ENDPOINT_URL` são removidos do ambiente do processo. O perfil configurado na máquina nunca é
  lido.
- As credenciais são `test`/`test`, e o endpoint é `http://127.0.0.1:14566`.
- Um hook do botocore (`require_local_url`) recusa qualquer requisição cujo
  destino não seja o loopback na porta do Floci, antes de ela sair.
- Uma operação que o emulador não implementa vira SKIP, nunca FAIL, e nunca
  troca o destino.

## O que a prova cobre

| Serviço | Operação |
| --- | --- |
| SQS | Fila com DLQ e redrive (`maxReceiveCount 2`), envio em lote com atributos, long polling, recebimento e exclusão com MD5 conferido, nenhuma reentrega depois do delete, mensagem envenenada indo para a DLQ, FIFO com ordem por grupo e deduplicação, exclusão verificada |
| DynamoDB | Tabela com GSI, escrita em lote de 30 itens, `GetItem` e `Query` por partição, `Query` no GSI, `PutItem` condicional que recusa duplicata, lock otimista que recusa o escritor desatualizado, transação tudo-ou-nada sem escrita parcial visível, exclusão verificada |

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_aws_data
py -3.10 -B -m cloud360.aws_data_proof   # cerca de 15 s; sobe e derruba o Floci AWS
```

Os testes unitários rodam sem Docker. Eles conferem o perfil nulo, a guarda
de loopback, o SKIP para operação não implementada e que um detalhe da
checagem não sobrescreve o veredito.

## Resultado

O código entrou no commit `acdc997`, e a rodada
`cloud360-pr31-awsdata-c0c0b264a441` rodou em árvore limpa: 18/18 PASS.

- 10 mensagens enviadas e recebidas com corpos conferidos, 0 reentregas.
- A mensagem envenenada foi para a DLQ depois de 2 recebimentos.
- O FIFO entregou `order-1`, `order-2` e `order-3` em ordem, e a duplicata foi
  descartada.
- A consulta por partição devolveu 10 itens e a do GSI, 6, como esperado.
- A duplicata, o escritor desatualizado e a transação com uma condição falsa
  foram recusados (`ConditionalCheckFailedException` e
  `TransactionCanceledException`), sem escrita parcial.
- Teardown com contêiner removido.

A matriz de mercado foi regenerada (`cloud360-pr28-market-8e3f3ed25c37`):
30/62 capacidades com prova. Mensageria (CLOUD-013), NoSQL (CLOUD-016) e
filas e eventos (CLOUD-029) passaram a D3.

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `b57ed20d1e69` | FAIL 17/18 | O detalhe `status: ACTIVE` da tabela sobrescrevia o veredito da checagem. O detalhe passou a se chamar `table_status`, e `check()` não deixa nenhum detalhe trocar nome ou status |
| `8041653467b4` | PASS 18/18 | Árvore com alterações |
| `c0c0b264a441` | PASS 18/18 | Árvore limpa |

## Limites

- É o comportamento do emulador, não da AWS. Visibilidade, throughput
  provisionado, capacidade sob demanda e limites de API não são medidos.
- Sem SNS, EventBridge, Kinesis nem DynamoDB Streams nesta prova.
- Lambda segue no PR-19: a invocação pelo Floci exige autorizar o socket do
  Docker, que é decisão do dono.
