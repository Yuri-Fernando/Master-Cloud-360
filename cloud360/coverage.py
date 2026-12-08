"""Service coverage of the canonical catalog v2: level per service and why each unproven one stays unproven.

  py -3.10 -B -m cloud360.coverage [--markdown docs/audit/SERVICE_COVERAGE.md]

Reads the imported catalog (_private/cloud360/catalog/catalog-v2.json), whose proof levels come only from verified
runs in the evidence index, and joins the reviewed justification below for every service still NOT_VERIFIED.
A justification that points to a service that now has proof is stale and is reported (the test suite fails on it),
as is an unproven service with no justification. Nothing here raises a level.
"""

import argparse
from collections import Counter
import json
from pathlib import Path

from cloud360 import catalog

ROOT = Path(__file__).resolve().parents[1]

# Why a service has no proof. Each category names what would change that, so the gap is actionable.
CATEGORIES = {
    "DOCKER_SOCKET_WITHHELD": ("O emulador implementa, mas precisa do socket do Docker, negado por política ao "
                               "floci-aws", "autorização explícita para um perfil isolado com socket"),
    "NOT_IN_PINNED_IMAGE": ("Consta do README atual do emulador, mas a imagem fixada no laboratório devolve 404",
                            "atualizar a imagem num ambiente isolado, com rollback, e repetir a varredura"),
    "NO_FREE_EMULATOR": ("Nenhum emulador do Floci nem emulador oficial gratuito cobre este produto",
                         "um emulador que o implemente; sem isso só nuvem real (custo ou crédito)"),
    "NO_CORRESPONDENCE": ("Há algo parecido no emulador, mas não é este produto; dar crédito seria transferir prova "
                          "entre serviços diferentes", "um ciclo que exercite o próprio produto"),
    "MANAGED_AI_PAID": ("Serviço gerenciado de modelos ou agentes: depende de modelos hospedados, créditos ou trial",
                        "nada dentro do custo zero; um LLM local seria equivalente, não o serviço"),
    "EDGE_NETWORK": ("Serviço de borda (CDN ou WAF) que só faz sentido na rede do provedor",
                     "nuvem real; o HAProxy local filtra Host, mas isso não é um WAF"),
}

GROUPS = {  # one reviewed reason for the four providers of an equivalence group
    "foundation-models": ("MANAGED_AI_PAID", "Bedrock, Foundry Models, Vertex AI e OCI Generative AI servem modelos "
                          "hospedados; não há emulador gratuito e o orçamento é R$ 0."),
    "ai-workflow---agents": ("MANAGED_AI_PAID", "Agentes gerenciados sobre modelos hospedados; o projeto tem RAG e "
                             "agente locais (pr24), mas são equivalentes, não o serviço."),
    "artifact-packages": ("NO_FREE_EMULATOR", "Repositórios de pacotes (CodeArtifact, Azure Artifacts, Artifact "
                          "Registry para pacotes, OCI Artifacts): nenhum emulador do laboratório expõe a API de "
                          "pacotes."),
    "cdn": ("EDGE_NETWORK", "CDN depende da rede de borda do provedor; o CloudFront do Floci provou o plano de "
            "controle, os outros três não têm emulador."),
    "web-firewall": ("EDGE_NETWORK", "WAF gerenciado; o AWS WAF do Floci provou regras guardadas (plano de controle). "
                     "Azure WAF, Cloud Armor e OCI WAF não têm emulador."),
    "data-catalog": ("NO_FREE_EMULATOR", "Purview, Dataplex e OCI Data Catalog não têm emulador; o Glue Data Catalog "
                     "da AWS tem prova de plano de dados no Floci."),
    "data-governance": ("NO_FREE_EMULATOR", "Purview, Dataplex e OCI Data Catalog/IAM não têm emulador; a Lake "
                        "Formation da AWS provou concessões no Floci."),
    "file-storage": ("NO_FREE_EMULATOR", "Azure Files, Filestore e OCI File Storage não estão nos emuladores; o EFS "
                     "da AWS provou o plano de controle."),
    "security-posture": ("NO_FREE_EMULATOR", "Defender for Cloud, Security Command Center e Cloud Guard não têm "
                         "emulador; o Security Hub do Floci provou habilitar e descrever."),
    "warehouse": ("NO_FREE_EMULATOR", "Synapse e Autonomous Data Warehouse não têm emulador; o BigQuery do floci-gcp "
                  "provou linhas gravadas e lidas (o SQL exige o socket)."),
    "query-on-object-storage": ("NO_FREE_EMULATOR", "Consulta SQL sobre arquivos no armazenamento de objetos: "
                                "Synapse Serverless, tabelas externas do BigQuery e OCI Data Flow não são emulados."),
    "managed-distributed-relational": ("NO_FREE_EMULATOR", "Cosmos DB/Azure SQL Hyperscale, Spanner/AlloyDB e "
                                       "Autonomous Database não são emulados; o Aurora da AWS provou o plano de "
                                       "controle."),
    "iot-message-ingestion": ("NO_FREE_EMULATOR", "IoT Core da AWS provou o plano de controle; Pub/Sub com parceiro "
                              "e OCI IoT Platform não têm emulador."),
    "budgets": ("NO_FREE_EMULATOR", "Azure Budgets e OCI Budgets não estão nos emuladores; AWS Budgets provou o "
                "plano de controle."),
    "workflow-orchestration": ("NO_FREE_EMULATOR", "Logic Apps devolve 404 no floci-az 0.17.0; Workflows (GCP) e "
                               "a composição Functions + Events da OCI não são emulados como orquestrador."),
}

SERVICES = {  # reviewed reason per service, where the group reason does not fit
    "aws.container-registry": ("DOCKER_SOCKET_WITHHELD", "Criar e descrever o repositório funcionaram; apagar exige o "
                               "registro de apoio que o Floci inicia pelo socket."),
    "aws.managed-container-jobs": ("DOCKER_SOCKET_WITHHELD", "RunTask aceito, mas a tarefa não sobe "
                                   "(TaskFailedToStart): o Floci roda tarefas como contêineres irmãos."),
    "aws.query-on-object-storage": ("DOCKER_SOCKET_WITHHELD", "A consulta do Athena falha ao abrir o socket "
                                    "(java.net.SocketException): o motor de SQL roda num contêiner."),
    "aws.warehouse": ("DOCKER_SOCKET_WITHHELD", "CreateCluster do Redshift tenta iniciar um contêiner e falha sem o "
                      "socket."),
    "azure.search-engine": ("NOT_IN_PINNED_IMAGE", "Microsoft.Search devolve 404 na floci-az 0.17.0."),
    "azure.managed-container-jobs": ("NOT_IN_PINNED_IMAGE", "Microsoft.App/jobs devolve 404 na floci-az 0.17.0."),
    "azure.iot-message-ingestion": ("NOT_IN_PINNED_IMAGE", "Microsoft.Devices/IotHubs devolve 404 na floci-az "
                                    "0.17.0."),
    "azure.block-storage": ("NOT_IN_PINNED_IMAGE", "Microsoft.Compute/disks devolve 404 na floci-az 0.17.0 "
                            "(\"Unsupported Microsoft.Compute path\")."),
    "azure.scheduler": ("NOT_IN_PINNED_IMAGE", "Microsoft.Logic/workflows (recorrência do Logic Apps) devolve 404 na "
                        "floci-az 0.17.0."),
    "azure.workflow-orchestration": ("NOT_IN_PINNED_IMAGE", "Microsoft.Logic/workflows devolve 404 na floci-az "
                                     "0.17.0."),
    "gcp.budgets": ("NOT_IN_PINNED_IMAGE", "As contas de faturamento respondem, mas a rota de budgets não existe na "
                    "floci-gcp 0.13.0."),
    "azure.application-identity": ("NO_CORRESPONDENCE", "O floci-az emula o Entra ID (tokens RS256 provados), não os "
                                   "fluxos de usuário do Entra External ID."),
    "oci.application-identity": ("NO_CORRESPONDENCE", "O README do floci-oci lista Identity Domains como não "
                                 "implementado; o IAM clássico tem prova própria."),
    "gcp.resource-management": ("NO_CORRESPONDENCE", "O floci-gcp só lê o projeto fixo (GET); criar e apagar projetos "
                                "ou pastas não existe, então não há ciclo."),
    "oci.managed-container-jobs": ("NO_CORRESPONDENCE", "O catálogo aponta Container Instances, já provado como "
                                   "runtime; execução até o fim como job exige o contêiner real."),
    "gcp.private-networking-endpoint": ("NO_FREE_EMULATOR", "Private Service Connect não está nas APIs do "
                                        "floci-gcp 0.13.0."),
    "gcp.managed-api": ("NO_FREE_EMULATOR", "API Gateway do GCP não está no floci-gcp."),
    "gcp.dns": ("NO_FREE_EMULATOR", "Cloud DNS não está no floci-gcp."),
    "gcp.in-memory-cache": ("NO_FREE_EMULATOR", "Memorystore não está no floci-gcp."),
    "gcp.asset-inventory": ("NO_FREE_EMULATOR", "Cloud Asset Inventory não está no floci-gcp."),
    "gcp.configuration-policy": ("NO_FREE_EMULATOR", "Organization Policy não está no floci-gcp."),
    "gcp.search-engine": ("NO_FREE_EMULATOR", "Vertex AI Search não tem emulador."),
    "oci.asset-inventory": ("NO_FREE_EMULATOR", "Resource Search não está no floci-oci 0.8.0."),
    "oci.block-storage": ("NO_FREE_EMULATOR", "Block Volume não está no floci-oci 0.8.0."),
    "oci.configuration-policy": ("NO_FREE_EMULATOR", "Cloud Guard não está no floci-oci; as Governance Rules de "
                                 "organização não são o mesmo produto."),
    "oci.scheduler": ("NO_FREE_EMULATOR", "Agendamento por Events + Functions exigiria invocar funções, que o "
                      "floci-oci só faz com o sidecar Fn Project (Docker)."),
    "oci.search-engine": ("NO_FREE_EMULATOR", "OCI Search with OpenSearch não está no floci-oci."),
}


def justification(service_id):
    group = service_id.split(".", 1)[1]
    reason = SERVICES.get(service_id) or GROUPS.get(group)
    if reason is None:
        return None
    category, text = reason
    why, unlock = CATEGORIES[category]
    return {"category": category, "reason": text, "category_meaning": why, "would_unlock": unlock}


def report(payload=None):
    payload = payload if payload is not None else catalog.read_json(catalog.REGISTRY / "catalog-v2.json")
    services = payload["services"]
    unproven = [row for row in services if row["proof_level"] == "NOT_VERIFIED"]
    missing = [row["id"] for row in unproven if justification(row["id"]) is None]
    proven_ids = {row["id"] for row in services if row["proof_level"] != "NOT_VERIFIED"}
    stale = sorted(key for key in SERVICES if key in proven_ids)
    by_provider = {p: Counter(r["proof_level"] for r in services if r["provider"] == p) for p in catalog.PROVIDERS}
    by_category = {}
    for row in services:
        bucket = by_category.setdefault(row["category"], Counter())
        bucket["total"] += 1
        bucket["proven"] += row["proof_level"] != "NOT_VERIFIED"
    by_tier = {}
    for row in services:
        bucket = by_tier.setdefault(row.get("market_relevance_tier", "?"), Counter())
        bucket["total"] += 1
        bucket["proven"] += row["proof_level"] != "NOT_VERIFIED"
    return {
        "source_sha256": payload["source_sha256"], "services": len(services),
        "proof_level": dict(Counter(r["proof_level"] for r in services)),
        "proven": len(services) - len(unproven), "unproven": len(unproven),
        "by_provider": {p: dict(c) for p, c in by_provider.items()},
        "by_category": {k: dict(v) for k, v in sorted(by_category.items())},
        "by_tier": {k: dict(v) for k, v in sorted(by_tier.items())},
        "unproven_rows": [{"id": r["id"], "service": r["service_name"], "tier": r.get("market_relevance_tier"),
                           "upstream_claim": r.get("upstream_floci_claim"), **(justification(r["id"]) or {})}
                          for r in unproven],
        "unproven_by_category": dict(Counter((justification(r["id"]) or {}).get("category", "MISSING")
                                             for r in unproven)),
        "missing_justification": missing, "stale_justification": stale,
    }


LABEL = catalog.PROOF_LEVELS


def markdown(data):
    lines = ["# Cobertura de serviços do catálogo v2", "",
             "Gerado por `py -3.10 -B -m cloud360.coverage --markdown docs/audit/SERVICE_COVERAGE.md` a partir do "
             "catálogo canônico importado (`_private/cloud360/catalog/catalog-v2.json`). Cada nível vem de uma "
             "execução PASS registrada no índice de evidências com o SHA-256 do artefato conferido; nada aqui "
             "eleva um nível.", "",
             f"Fonte: catálogo v2, SHA-256 `{data['source_sha256']}`.", "",
             f"**{data['proven']} de {data['services']} serviços com alguma prova "
             f"({100 * data['proven'] / data['services']:.1f}%)**; {data['unproven']} sem prova, cada um com "
             "justificativa abaixo.", "", "## Por nível", "", "| Nível | Serviços |", "|---|---:|"]
    for level in LABEL:
        if data["proof_level"].get(level):
            lines.append(f"| {LABEL[level]} | {data['proof_level'][level]} |")
    lines += ["", "## Por provedor", "", "| Provedor | Com prova | Plano de dados | Plano de controle | "
              "Open source | Real | Sem prova | Cobertura |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for provider, counts in data["by_provider"].items():
        total = sum(counts.values())
        none = counts.get("NOT_VERIFIED", 0)
        real = counts.get("REAL_ACTIVE", 0) + counts.get("REAL_VALIDATED", 0)
        lines.append(f"| {catalog.PROVIDER_NAMES[provider]} | {total - none} | "
                     f"{counts.get('DATA_PLANE_VERIFIED_LOCAL', 0)} | {counts.get('EMULATOR_CONTROL_PLANE', 0)} | "
                     f"{counts.get('PATTERN_OSS_LOCAL', 0) + counts.get('LOCAL_CONTRACT', 0)} | {real} | {none} | "
                     f"{100 * (total - none) / total:.1f}% |")
    lines += ["", "## Por categoria", "", "| Categoria | Com prova | Total |", "|---|---:|---:|"]
    for category, counts in data["by_category"].items():
        lines.append(f"| {category} | {counts.get('proven', 0)} | {counts['total']} |")
    lines += ["", "## Por relevância de mercado (catálogo v2)", "", "| Faixa | Com prova | Total |",
              "|---|---:|---:|"]
    for tier, counts in data["by_tier"].items():
        lines.append(f"| {tier} | {counts.get('proven', 0)} | {counts['total']} |")
    lines += ["", "## Serviços sem prova e por quê", ""]
    for category, (why, unlock) in CATEGORIES.items():
        rows = [r for r in data["unproven_rows"] if r.get("category") == category]
        if not rows:
            continue
        lines += [f"### {category} ({len(rows)})", "", f"{why}. Destravaria: {unlock}.", "",
                  "| Serviço | Nome | Faixa | Razão |", "|---|---|---|---|"]
        lines += [f"| `{r['id']}` | {r['service']} | {r['tier']} | {r['reason']} |" for r in rows]
        lines.append("")
    if data["missing_justification"] or data["stale_justification"]:
        lines += ["## Inconsistências", "", f"Sem justificativa: {data['missing_justification']}", "",
                  f"Justificativa obsoleta (serviço já provado): {data['stale_justification']}", ""]
    return "\n".join(lines).rstrip() + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markdown", help="write the Portuguese report to this path")
    args = parser.parse_args()
    data = report()
    if args.markdown:
        Path(args.markdown).write_text(markdown(data), encoding="utf-8", newline="\n")
    summary = {k: data[k] for k in ("services", "proven", "unproven", "proof_level", "unproven_by_category",
                                    "missing_justification", "stale_justification")}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 1 if data["missing_justification"] or data["stale_justification"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
