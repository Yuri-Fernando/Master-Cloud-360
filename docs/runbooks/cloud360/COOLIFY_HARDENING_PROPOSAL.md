# Proposta de endurecimento do Coolify na VPS Oracle

Esta é uma proposta, e nada aqui foi aplicado. Cada passo depende de autorização expressa do dono, conforme a
REAUDITORIA §8.1 e §15. A VPS, o Coolify, o UFW, a Security List e o Tailscale continuam como estavam.

## Situação medida

| Item | Estado | Origem |
|---|---|---|
| Host | ARM64, Ubuntu 24.04, 2 OCPU, 12 GB | `oracle_showcase_2026_12_08.vps_audit` |
| Coolify | 4.7.10 | idem |
| Portas 8000 (painel), 6001 (realtime) e 6002 (terminal) | Publicadas pelo Docker em `0.0.0.0` | idem |
| Acesso externo a essas portas | Fechado: verificado de fora (`verify`, checagens de porta fechada para 8000, 6001, 6002 e 111) | `cloud360-oracle-verify-4cb4cea2e588` |
| Quem bloqueia | Só a Security List da OCI. O Docker grava regras próprias de iptables, que passam por fora do UFW | idem |
| Acesso administrativo | Pelo Tailscale (`ssh ubuntu@<ip-tailscale-da-vps>`) | regra do dono |
| RPCbind / 111 | Desativado, porta fechada | regra do dono |

O achado não mostra exposição pública hoje. É uma falha de defesa em profundidade: se uma única camada
(a Security List) for alterada por engano, o painel do Coolify fica público, porque o firewall do host não age
sobre portas publicadas pelo Docker.

## Objetivo

Que as portas administrativas fiquem inacessíveis fora do tailnet mesmo se a Security List for aberta. O acesso
pelo Tailscale e a vitrine pública (Funnel :8443 → 127.0.0.1:8780) não devem mudar.

## Opções, em ordem de recomendação

### A. Publicar só no loopback e entrar pelo `tailscale serve` (recomendada)

1. Fazer backup de `/data/coolify/source/` (`.env`, `docker-compose*.yml`) e do banco do Coolify (seção Backup).
2. Criar `/data/coolify/source/docker-compose.custom.yml` substituindo as portas, não somando:

   ```yaml
   services:
     coolify:
       ports: !override
         - "127.0.0.1:8000:8080"
     soketi:
       ports: !override
         - "127.0.0.1:6001:6001"
         - "127.0.0.1:6002:6002"
   ```

   Sem `!override`, o Compose concatena listas de `ports` e o bind em `0.0.0.0` continua lá. Essa tag exige
   Compose v2.24 ou mais novo, então é preciso conferir `docker compose version` antes. Também é preciso conferir,
   na 4.7.10, se o `upgrade.sh` do Coolify inclui o `docker-compose.custom.yml`: se não incluir, uma atualização
   desfaz a mudança.
3. Recriar só os contêineres do Coolify pelo procedimento oficial de upgrade/restart, nunca com
   `docker system prune` nem mexendo em outros projetos.
4. Acesso privado: `tailscale serve --bg --https=9443 http://127.0.0.1:8000`, que fica só no tailnet e não usa
   Funnel. A porta 8443 continua da vitrine. O realtime (6001/6002) precisa do mesmo host e porta que o painel
   espera. Se o terminal web falhar atrás do proxy, a alternativa é o túnel SSH da opção C.
5. Verificar:
   - `ss -ltnp` mostra 8000/6001/6002 só em `127.0.0.1`;
   - `curl` pelo IP público continua recusado;
   - o painel abre pelo endereço `*.ts.net:9443` só de dentro do tailnet;
   - a vitrine continua 200.
6. Reverter: apagar o `docker-compose.custom.yml` e recriar os contêineres do Coolify. O backup do passo 1 garante
   o estado anterior.

Risco: baixo para os dados, porque só os binds mudam. O risco operacional é perder o terminal web até o
proxy ser ajustado.

### B. Bloquear na cadeia `DOCKER-USER` do iptables (complementar)

O Docker consulta a cadeia `DOCKER-USER` antes das próprias regras, e o UFW não age ali. Uma regra que descarta
tráfego para 8000/6001/6002 que não venha de `lo` nem de `tailscale0` fecha as portas mesmo com bind em `0.0.0.0`:

```bash
iptables -I DOCKER-USER -p tcp -m multiport --dports 8080,6001,6002 ! -i tailscale0 ! -s 127.0.0.0/8 -j DROP
```

A porta casada é a do contêiner depois do DNAT (8080 para o painel). Ela precisa persistir no boot, por exemplo
com `iptables-persistent` ou um drop-in do serviço Docker. É mudança de firewall, então exige autorização.
Reverter: `iptables -D DOCKER-USER` com a mesma regra.

### C. Só túnel SSH (zero mudança no servidor)

`ssh -L 8000:127.0.0.1:8000 -L 6001:127.0.0.1:6001 -L 6002:127.0.0.1:6002 ubuntu@<ip-tailscale-da-vps>`. Isso já
funciona hoje para o operador. Não remove o bind em `0.0.0.0`, então não resolve o achado sozinho, mas serve de
acesso de emergência para A e B.

### D. Network Security Group na OCI (camada adicional)

Uma NSG na VNIC com regra de entrada só para 22/tcp (se mantida), 41641/udp (Tailscale direto) e o que a vitrine
precisar. Assim a regra deixa de depender de uma Security List compartilhada pela subnet. Não substitui A nem B,
porque continua sendo controle da nuvem, não do host.

## Controles de acesso e auditoria (sem mudança de rede)

- Coolify:
  - registro de novos usuários desligado;
  - 2FA para a conta administrativa;
  - senha longa;
  - revisar tokens de API e chaves SSH cadastradas, removendo as que não são usadas.
- Auditoria:
  - logs do Coolify;
  - `/var/log/auth.log`;
  - `tailscale status` e log de acesso do tailnet;
  - eventos de Audit da OCI sobre a Security List, que mostram quem mudou a regra e quando.
- Alerta: a checagem externa de portas fechadas já existe (`tools.oracle_showcase verify`). Rodá-la depois de
  qualquer mudança de rede.

## Backup e recuperação do próprio Coolify

- Antes de qualquer passo, copiar `/data/coolify/source/.env` (contém `APP_KEY`; sem ela os segredos cifrados no
  banco ficam ilegíveis), `/data/coolify/ssh/keys` e um dump do PostgreSQL do Coolify. O destino é a pasta externa já
  usada pelo backup da vitrine, fora do repositório.
- A vitrine Cloud 360 não depende do Coolify: ela roda num projeto Compose isolado (`cloud360`) e já tem restore
  provado fora da VPS (`tools.oracle_restore`, 16/16).

## O que muda na postura

| Camada | Hoje | Depois de A + B |
|---|---|---|
| Security List OCI | bloqueia | bloqueia |
| Firewall do host para portas Docker | inexistente (Docker passa por fora do UFW) | `DOCKER-USER` descarta fora do tailnet |
| Bind do processo | `0.0.0.0` | `127.0.0.1` |
| Acesso administrativo | Tailscale + SSH | Tailscale (`serve` só no tailnet) + SSH |
