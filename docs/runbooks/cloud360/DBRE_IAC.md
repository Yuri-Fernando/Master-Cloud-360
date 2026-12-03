# PR-17 · Migrações Flyway e IaC PostgreSQL

Laboratório local de DBRE e infraestrutura como código. Custo em nuvem real: R$ 0.
Nada aqui fala com uma conta cloud: o banco roda em container efêmero e o
Terraform só alcança o Floci AWS em `127.0.0.1`.

## Componentes

| Peça | Arquivo | Papel |
| --- | --- | --- |
| Migrações | `cloud360/labs/dbre/migrations/V1..V3` | Tabela `purchases`, índice por cliente, coluna `currency` com default `BRL` |
| Caso negativo | `cloud360/labs/dbre/negative/V4__cap_amount.sql` | `CHECK` que os dados existentes violam. Fica fora da location aplicada |
| Perfil `dbre` | `cloud360/labs/compose.yml` | PostgreSQL 16 em `tmpfs`, sem porta no host. Flyway 10.10.0 no perfil `migrate`, scripts montados `:ro` |
| Prova DBRE | `cloud360/flyway_proof.py` | 12 verificações, da base vazia ao teardown |
| Módulo IaC | `cloud360/iac/postgres/` | VPC, subnets, SG, parameter group e `aws_db_instance` PostgreSQL |
| Prova IaC | `cloud360/iac_proof.py` | 14 verificações: fmt, init, validate, Trivy, guardas, plan, apply e destroy no Floci |
| Testes estáticos | `cloud360/tests/test_dbre.py` | Versões contíguas, sem `DROP`/`TRUNCATE`/`DELETE`, provider sem caminho para AWS real |

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_dbre
py -3.10 -B -m cloud360.flyway_proof   # sobe e derruba o perfil dbre
py -3.10 -B -m cloud360.iac_proof      # sobe e derruba o floci-aws
```

O `iac_proof` copia o módulo para `D:/Claude Temp/staging/cloud360-iac/<run>`,
usa o cache de plugins em `D:/Claude Temp/cache/terraform` e remove do ambiente
`AWS_*`, `TF_VAR_*`, `TF_CLI_*`, `AZURE_*`, `GOOGLE_*` e `ARM_*`. Os arquivos de
credencial e config da AWS apontam para um arquivo vazio, e o metadata de
instância fica desligado.

## Fail-closed do provider

- `emulator_endpoint` não tem default e precisa ser `http://` em loopback com
  porta explícita. Um endpoint `amazonaws.com`, um IP de rede privada ou um
  endpoint sem porta são recusados na validação da variável, antes de qualquer
  chamada.
- As credenciais são as literais `test`/`test`. O provider não aceita perfil,
  arquivo de credenciais nem `assume_role`.
- As outras variáveis também recusam valores inseguros: `app_cidr` não pode ser
  `0.0.0.0/0`, o backup fica entre 1 e 35 dias e o engine entre 14 e 17.

## Controles do banco no módulo

Criptografia em repouso, senha mestre gerenciada pelo Secrets Manager, instância
sem acesso público, autenticação IAM, `rds.force_ssl=1`, log de consultas lentas,
exportação de logs para o CloudWatch e SG com entrada só a partir de `app_cidr`.
O plano é verificado na prova (`plan_enforces_db_controls`).

### Achados do Trivy aceitos no lab

| ID | Severidade | Motivo |
| --- | --- | --- |
| AWS-0133 | LOW | Performance Insights desligado para manter o lab mínimo. Ligar em ambiente real |
| AWS-0177 | MEDIUM | Deletion protection desligado para que a prova consiga destruir. Ligar em ambiente real |
| AWS-0178 | MEDIUM | O módulo ainda não cria VPC flow logs. Lacuna registrada |

O AWS-0176 (autenticação IAM) foi corrigido nesta entrega.

## Resultados

Commit `7f94779`, árvore limpa.

- **DBRE** · 12/12 PASS (run `04a2efeade34`). Upgrade de V1 para V3 com
  40.000 linhas preservadas (hash md5 igual) e `currency` preenchida. O plano
  da consulta por cliente trocou de `purchases_pkey` para `purchases_customer`.
  O script V2 editado foi detectado como `CHECKSUM_MISMATCH`. O V4 falhou e o
  PostgreSQL desfez tudo (DDL transacional): dados, histórico e constraints
  intactos. Dump/restore manteve linhas e histórico, e o `validate` passou na
  base restaurada. O rebuild do zero chegou ao mesmo schema e índices.
- **IaC** · 14/14 PASS (run `40e5d1bd0006`). O plano tinha 8 recursos, e o apply
  no Floci criou 9 entradas no state (incluindo o data source de zonas). O
  destroy deixou o state vazio. O Trivy não encontrou nada nos arquivos do lab.

## Observações

- Com `-outputType=json`, o Flyway 10.10.0 sai com código 0 mesmo quando o
  `validate` falha. A prova lê `validationSuccessful` e o código de erro em vez
  do exit code.
- O apply no Floci prova o fluxo de IaC e o contrato do provider. Não prova que
  uma instância PostgreSQL real subiria com esses parâmetros.
