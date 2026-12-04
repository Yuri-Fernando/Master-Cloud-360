# PR-29 · Lab C em k3s

Este lab cobre o Laboratório C (Platform Engineering) do plano, em escala de
uma máquina. Um k3s de um nó, descartável, roda o workload de crédito a partir
do código deste repositório. O estado desejado fica nos YAML de
`cloud360/labs/k8s` e é aplicado como um controlador GitOps faria.

Custo em nuvem real: R$ 0. Nada sai do loopback.

## Peças

| Peça | Onde | Detalhe |
| --- | --- | --- |
| Cluster | `cloud360/labs/compose.yml`, perfil `k8s` | `rancher/k3s:v1.34.13-k3s1`, fixado por digest (atualizado em 04/12/2026 a partir da `v1.33.1-k3s1`). Veja abaixo |
| Namespace | `cloud360/labs/k8s/namespace.yaml` | Pod Security `restricted` em modo enforce, ResourceQuota e LimitRange |
| Workload | `cloud360/labs/k8s/workload.yaml` | Deployment, Service NodePort 30780, PDB e HPA. Veja abaixo |
| Código | ConfigMap `workload-code`, gerado por `cloud360/k8s_proof.py` | Os cinco arquivos que o workload importa, com o SHA-256 carimbado no template do pod |
| Imagem | `python:3.10-slim`, importada do cache do Docker por `ctr images import` | A prova confere o digest do índice (`sha256:6ff50646…`) e que todos os pods rodam a imagem importada |

O contêiner do k3s:

- é privilegiado, porque o k3s precisa do próprio containerd, de cgroups e de
  iptables;
- roda dentro da VM do Docker Desktop;
- publica só as portas 16443 e 18780 em 127.0.0.1;
- guarda o estado num volume anônimo, que é apagado no teardown;
- tem os add-ons de ingress, load balancer, storage e DNS desligados.

O Deployment do workload:

- usa rolling update com `maxSurge 1` e `maxUnavailable 0`;
- tem readiness e liveness com o cabeçalho `Host: 127.0.0.1:8780`;
- usa `preStop` de 4 s;
- roda com root filesystem somente leitura, sem capabilities e sem token de
  service account;
- não declara `replicas`, porque o HPA (3 a 6 réplicas, CPU a 50 %) é o dono
  da contagem.

O workload ganhou `--bind 0.0.0.0`, só para o namespace de rede do pod. O
padrão continua sendo 127.0.0.1. A checagem do cabeçalho Host continua
valendo: um Host estranho recebe 403 também dentro do cluster.

O `kubectl` roda dentro do contêiner do k3s. Nenhum kubeconfig ou certificado
de cliente é gravado no host.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_k8s
py -3.10 -B -m cloud360.k8s_proof      # cerca de 5 minutos
```

Na primeira subida, o k3s baixa o metrics-server e a imagem `pause` do Docker
Hub. São imagens pequenas e públicas, e nenhuma conta é usada.

## Resultado

O código entrou no commit `d7c11bf`, e a rodada
`cloud360-pr29-k8s-3ac25949030b` rodou em árvore limpa: 19/19 PASS.

| Check | Medida |
| --- | --- |
| Cluster pronto | 18,0 s; deploy com 3 pods prontos em 22,4 s |
| Pod privilegiado | Recusado pelo Pod Security antes de existir (`--dry-run=server`) |
| Tráfego pelo NodePort | 60/60 respostas 200, com 3 endpoints prontos |
| Rolling update (v1 → v2) | 1.047 requisições durante a troca, 0 falhas |
| Commit ruim (readiness quebrada) | O rollout parou no prazo de 45 s, e os 3 pods antigos seguiram servindo. O `rollout undo` voltou para v2, e o estado vivo ficou igual ao desejado (`kubectl diff` vazio). 1.681 requisições, 0 falhas |
| Self-healing | Um pod apagado foi substituído em 10,7 s, com 355 requisições e 0 falhas |
| Drift | O PDB foi apagado e a quota foi alterada à mão. O `kubectl diff` acusou os dois, e o re-apply do estado desejado os restaurou |
| HPA | Saiu de 3 réplicas, com CPU em 32 %, para 6 sob carga, em 35 s |
| Teardown | Contêiner e volume removidos, portas livres |

## Histórico das rodadas

| Rodada | Resultado | Causa |
| --- | --- | --- |
| `4a8f83bb11eb` | FAIL | `ctr images ls -q` lista nomes e não digests; a checagem passou a usar a listagem completa |
| `7c3d2d481b60` | FAIL | O CRI não resolve tag mais digest de imagem importada (`ErrImageNeverPull`); o manifesto passou a usar a tag, e a prova confere a imagem de cada pod |
| `bea08d160326` | FAIL | O `imageID` é o digest da configuração da plataforma, não o do índice; a comparação passou a ser com o id que o `crictl` dá à referência importada |
| `b5c63c196d32` | FAIL 16/19 | O manifesto declarava `replicas: 3` enquanto o HPA já tinha escalado para 6, o que aparecia como drift e quebrava a espera de self-healing. O manifesto deixou de declarar réplicas |
| `258b1a5e018e` | PASS 19/19 | Árvore com alterações |
| `3ac25949030b` | PASS 19/19 | Árvore limpa |

## Limites

- Um nó só. Não há EKS, AKS, GKE nem OKE: o plano aceita k3s no lugar deles.
- GitOps sem Argo CD nem Flux: o reconciliador é a própria prova (render,
  apply e diff). Um controlador de pull (CLOUD-041) fica pendente.
- Não há registry: a imagem vem do cache local. Por isso o CLOUD-012 cobre
  imagem fixada e execução, não ECR, ACR ou Artifact Registry.
- O HPA usa CPU do metrics-server, sem métricas customizadas nem KEDA.
