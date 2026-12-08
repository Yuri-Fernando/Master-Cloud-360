"""Validate Cloud 360 source pins and catalog only locally proven operations."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from tools.context_ingest import atomic_json, safe_tree_path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "_private/cloud360/catalog"
SOURCES = {
    "v1": ("MASTER_CLOUD_360_SEED_SERVICE_CATALOG_2026-11-23.json",
           "3cf35f17113853ce3591c22a305abf1de097f1cb6462186a9b756171b9dbf9bf"),
    "v2": ("MASTER_CLOUD_360_CATALOGO_VAGAS_FLOCI_v2_2026-11-23.json",
           "e253511ae827042f3de6615da747b051d4096fcc1465333a880e39c2ba012d5a"),
    "capabilities": ("MASTER_CLOUD_360_MATRIZ_CAPACIDADES_SEED_2026-11-23.json",
                     "e39d6cab2f2e992e70820035efd57844a5c5ede49b16f16d9f9f1cb995f1658f"),
}
PROVIDERS = ("aws", "azure", "gcp", "oci")
LINKS = {
    "aws.object-storage": "CLOUD-001", "azure.object-storage": "CLOUD-001",
    "gcp.object-storage": "CLOUD-001", "gcp.publish-subscribe": "CLOUD-014",
    "oci.object-storage": "CLOUD-001", "oci.queue": "CLOUD-013",
}
STORAGE = ("create_container", "list_containers", "upload", "list_objects", "download_sha256",
           "delete_object", "verify_object_removed", "delete_container", "verify_container_removed")
PUBSUB = ("create_topic", "create_subscription", "publish_message", "pull_message",
          "verify_message_sha256", "acknowledge_message", "verify_no_redelivery", "delete_subscription",
          "verify_subscription_removed", "delete_topic", "verify_topic_removed")
QUEUE = ("create_queue", "verify_queue_listed", "put_message", "get_message", "verify_message_sha256",
         "delete_message", "verify_no_redelivery", "put_poison_message", "deliveries_exhausted_without_delete",
         "verify_message_in_dlq", "delete_queue", "verify_queue_removed")
LIMIT = 2 * 1024 * 1024


def read_json(path, expected_sha=None):
    if not safe_tree_path(path, ROOT):
        raise ValueError("linked catalog or evidence path")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError(f"input exceeds the catalog size limit: {path.name}")
    if expected_sha is not None and sha256(data).hexdigest() != expected_sha:
        raise ValueError(f"unexpected SHA-256: {path.name}")
    return json.loads(data.decode("utf-8-sig"))


def source(key):
    name, digest = SOURCES[key]
    candidates = [path for inbox in (ROOT / "handoff/inbox", ROOT / "00_INBOX_REFERENCIAS")
                  for path in inbox.rglob(name)]
    if not candidates:
        raise FileNotFoundError(f"source {key} is missing: {name}")
    if len(candidates) != 1:
        raise ValueError(f"source {key} has multiple inbox copies")
    return read_json(candidates[0], digest)


def normalize_services(rows):
    result = {}
    groups = {}
    for row in rows:
        provider, group = row["provider"], row["equivalence_group"]
        if provider not in PROVIDERS or not re.fullmatch(r"[a-z0-9-]+", group):
            raise ValueError("invalid service provider or equivalence group")
        key = row["id"]
        if key != f"{provider}.{group}" or key in result:
            raise ValueError(f"invalid or duplicate service ID: {key}")
        if any(not isinstance(row[field], str) or not row[field].strip()
               for field in ("service_name", "category")):
            raise ValueError(f"missing catalog fields: {key}")
        if type(row["priority"]) is not int or row["priority"] not in (1, 2, 3):
            raise ValueError(f"invalid priority: {key}")
        result[key] = {field: row[field] for field in (
            "id", "provider", "equivalence_group", "service_name", "category", "priority")}
        groups.setdefault(group, set()).add(provider)
    if len(groups) != 58 or any(providers != set(PROVIDERS) for providers in groups.values()):
        raise ValueError("expected 58 groups with exactly one row per provider")
    return result


def normalize_capabilities(rows):
    result = {}
    for row in rows:
        key = row["id"]
        if not re.fullmatch(r"CLOUD-[0-9]{3}", key) or key in result:
            raise ValueError(f"invalid or duplicate capability ID: {key}")
        result[key] = {field: row[field] for field in ("id", "capability", "domain", "tier")}
    if len(result) != 62:
        raise ValueError("expected 62 capabilities")
    return result


def operation_proofs(index):
    candidates = [*index["pr02"]["storage_runs"], *index["pr03"]["runs"]]
    proofs = {}
    for row in sorted(candidates, key=lambda item: item["started_utc"]):
        if row["status"] != "DATA_PLANE_VERIFIED_LOCAL" or not row["teardown_verified"]:
            continue
        relative = Path(row["artifact"])
        if (relative.is_absolute() or ".." in relative.parts
                or relative.parts[:3] != ("_private", "cloud360", "evidence")):
            raise ValueError("evidence outside the local evidence directory")
        try:
            raw = read_json(ROOT / relative, row["sha256"])
        except FileNotFoundError:
            continue
        if any(raw[field] != row[field] for field in ("run_id", "source_commit", "image_digests", "status")):
            raise ValueError("evidence index and run disagree")
        if raw["real_cloud_spend_brl"] != 0 or not raw["image_digests"]:
            raise ValueError("invalid evidence scope or runtime digest")
        provider = raw["provider"]
        passed = {step["name"] for step in raw["checks"] if step["status"] == "PASS"}
        if "verify_docker_teardown" not in passed:
            continue
        if provider in PROVIDERS and set(STORAGE).issubset(passed):
            proofs[f"{provider}.object-storage"] = describe_proof(raw, row, STORAGE)
        if provider == "gcp" and set(PUBSUB).issubset(passed):
            proofs["gcp.publish-subscribe"] = describe_proof(raw, row, PUBSUB)
        if provider == "oci" and set(QUEUE).issubset(passed):
            proofs["oci.queue"] = describe_proof(raw, row, QUEUE)
    return proofs


# Proof levels, strongest first. Only DATA_PLANE_VERIFIED_LOCAL sets runtime_status (the original contract).
PROOF_LEVELS = {
    "REAL_ACTIVE": "Real ativo agora",
    "REAL_VALIDATED": "Real validado e desligado",
    "DATA_PLANE_VERIFIED_LOCAL": "Plano de dados provado no emulador",
    "EMULATOR_CONTROL_PLANE": "Plano de controle provado no emulador",
    "LOCAL_CONTRACT": "Mesmo artefato provado em contêiner local",
    "PATTERN_OSS_LOCAL": "Padrão provado com equivalente open source local",
    "NOT_VERIFIED": "Sem prova",
}
OSS = "PATTERN_OSS_LOCAL"
# Reviewed mapping: (catalog id or "*.group" for the 4 providers, level, index key, run selector, what it proves).
REVIEWED = (
    ("oci.virtual-machine", "REAL_ACTIVE", "oracle_showcase_2026_12_08", "cloud360-oracle-verify-",
     "VM A1 ARM64 Always Free servindo a vitrine; verificação pública"),
    ("aws.serverless-function", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-aws-aws-up-",
     "Lambda arm64 com alias, chamada pela HTTP API e comparada com o core"),
    ("aws.managed-api", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-aws-aws-up-",
     "HTTP API com throttling na frente da Lambda"),
    ("aws.logging", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-aws-aws-up-",
     "log group da Lambda com retenção de 1 dia"),
    ("aws.identity-and-access", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-aws-aws-up-",
     "role mínima da Lambda criada e removida"),
    ("gcp.container-runtime", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-gcp-gcp-up-",
     "Cloud Run privado; chamada sem token devolve 403"),
    ("gcp.container-registry", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-gcp-gcp-up-",
     "imagem enviada ao Artifact Registry e repositório removido"),
    ("azure.serverless-function", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-azure-azure-up-",
     "Function App Consumption; chamada sem chave devolve 401"),
    ("azure.object-storage", "REAL_VALIDATED", "clouds_live_2026_12_08", "cloud360-deploy-azure-azure-up-",
     "conta de storage TLS 1.2 sem acesso público, base da Function"),
    ("aws.serverless-function", "DATA_PLANE_VERIFIED_LOCAL", "clouds_live_2026_12_08", "cloud360-deploy-aws-floci-up-",
     "Lambda invocada no Floci pela HTTP API, resposta igual ao core"),
    ("aws.managed-api", "DATA_PLANE_VERIFIED_LOCAL", "clouds_live_2026_12_08", "cloud360-deploy-aws-floci-up-",
     "HTTP API no Floci roteando para a Lambda"),
    ("aws.queue", "DATA_PLANE_VERIFIED_LOCAL", "pr31", "cloud360-pr31-awsdata-",
     "SQS: lote, long polling, DLQ, FIFO e deduplicação"),
    ("aws.document-nosql", "DATA_PLANE_VERIFIED_LOCAL", "pr31", "cloud360-pr31-awsdata-",
     "DynamoDB: GSI, lote, condicional, lock otimista e transação"),
    ("aws.relational-postgresql", "EMULATOR_CONTROL_PLANE", "pr17", "cloud360-pr17-iac-",
     "módulo Terraform PostgreSQL/RDS aplicado e destruído no Floci"),
    ("gcp.container-runtime", "LOCAL_CONTRACT", "clouds_live_2026_12_08", "cloud360-deploy-gcp-local-full-",
     "mesma imagem do Cloud Run, endurecida, em loopback"),
    ("azure.serverless-function", "LOCAL_CONTRACT", "clouds_live_2026_12_08", "cloud360-deploy-azure-local-full-",
     "o mesmo function_app.py num host substituto documentado"),
    ("*.load-balancer", OSS, "pr22", "", "HAProxy: distribuição, failover, retorno e drenagem"),
    ("*.managed-kubernetes", OSS, "pr29", "", "k3s: rollout com probes, rollback, self-healing e drift"),
    ("*.streaming", OSS, "pr18", "", "Redpanda (protocolo Kafka) até Bronze e Delta"),
    ("*.etl-data-pipeline", OSS, "pr18", "", "Spark 3.5 com Delta 3.2"),
    ("*.relational-postgresql", OSS, "pr17", "", "PostgreSQL 16 com Flyway: migração, rollback e restore"),
    ("*.metrics", OSS, "pr15", "", "Prometheus com regras e Alertmanager"),
    ("*.logging", OSS, "pr15", "", "Loki com Promtail"),
    ("*.distributed-tracing", OSS, "pr16", "", "Jaeger com traceparent W3C e OTLP"),
    ("*.dashboards", OSS, "pr16", "", "Grafana provisionado"),
    ("*.business-intelligence", OSS, "pr27", "", "Grafana BI sobre PostgreSQL somente SELECT"),
    ("*.model-serving", OSS, "pr22", "", "workload de score com três réplicas atrás do balanceador"),
    ("*.infrastructure-as-code", OSS, "pr17", "", "Terraform com fmt, validate, plan, apply e destroy"),
    ("*.build-service", OSS, "pr30", "", "CI numa cópia limpa do commit, local e GitHub Actions"),
)
SWEEP_PREFIX = "floci_sweep_"
SWEEP_LEVELS = {"DATA_PLANE": "DATA_PLANE_VERIFIED_LOCAL", "CONTROL_PLANE": "EMULATOR_CONTROL_PLANE"}
# A cycle run on a substitute proves the substitute, not the catalogued service: no credit in the catalog.
SWEEP_SUBSTITUTES = {"aws.configuration-policy": "SSM Parameter Store no lugar do AWS Config, que o Floci não emula"}


def _runs(entry):
    rows = []
    for key, value in entry.items():
        if isinstance(value, list) and key.endswith("runs"):
            rows += [row for row in value if isinstance(row, dict)]
        elif isinstance(value, dict) and key.endswith("_run"):
            rows.append(value)
    return rows


def _verified_run(entry, prefix):
    """Newest PASS run whose id starts with prefix and whose artifact, when present here, matches its SHA-256."""
    for row in sorted(_runs(entry), key=lambda r: str(r.get("finished_utc") or r.get("started_utc") or ""),
                      reverse=True):
        if row.get("status") != "PASS" or not str(row.get("run_id", "")).startswith(prefix):
            continue
        artifact, digest = row.get("artifact"), row.get("sha256")
        if artifact and digest:
            relative = Path(artifact)
            if relative.is_absolute() or ".." in relative.parts or relative.parts[:3] != ("_private", "cloud360",
                                                                                           "evidence"):
                continue
            try:
                read_json(ROOT / relative, digest)
            except (FileNotFoundError, ValueError):
                continue
        return row
    return None


def extended_proofs(index, services):
    """Every reviewed proof per catalog id, checked against the evidence index (and artifact hashes)."""
    found = {}
    for target, level, key, prefix, note in REVIEWED:
        entry = index.get(key)
        if not isinstance(entry, dict) or entry.get("status") != "PASS":
            continue
        run = _verified_run(entry, prefix) if prefix else None
        if prefix and run is None:
            continue
        ids = [f"{p}.{target[2:]}" for p in PROVIDERS] if target.startswith("*.") else [target]
        for service_id in ids:
            if service_id in services:
                found.setdefault(service_id, []).append({"level": level, "evidence_key": key,
                                                         "run_id": run["run_id"] if run else None, "proves": note})
    sweeps = sorted(k for k in index if k.startswith(SWEEP_PREFIX) and isinstance(index[k], dict))
    if sweeps:
        entry = index[sweeps[-1]]
        run = _verified_run(entry, "cloud360-floci-sweep-") if entry.get("status") == "PASS" else None
        if run:
            raw = read_json(ROOT / run["artifact"], run["sha256"])
            for service_id, row in raw.get("services", {}).items():
                level = SWEEP_LEVELS.get(row.get("level"))
                if level and service_id in services and service_id not in SWEEP_SUBSTITUTES:
                    found.setdefault(service_id, []).append({"level": level, "evidence_key": sweeps[-1],
                                                             "run_id": run["run_id"],
                                                             "proves": f"{row['service']}: ciclo no Floci AWS"})
    order = list(PROOF_LEVELS)
    return {key: sorted(rows, key=lambda r: order.index(r["level"])) for key, rows in found.items()}


def describe_proof(raw, row, operations):
    return {"run_id": raw["run_id"], "source_commit": raw["source_commit"],
            "image": raw["image"], "image_digests": raw["image_digests"],
            "artifact_sha256": row["sha256"], "verified_operations": list(operations)}


def build(version):
    services = normalize_services(source(version)["services"])
    capabilities = normalize_capabilities(source("capabilities")["capabilities"])
    proofs = operation_proofs(read_json(ROOT / "docs/evidence/cloud360/index.json"))
    relations = []
    for service_id, capability_id in LINKS.items():
        if service_id not in services or capability_id not in capabilities:
            raise ValueError(f"catalog does not contain reviewed relationship {service_id}")
        relations.append({"service_id": service_id, "capability_id": capability_id})
    index = read_json(ROOT / "docs/evidence/cloud360/index.json")
    extended = extended_proofs(index, services)
    for key, row in services.items():
        rows = extended.get(key, [])
        if key in proofs:
            rows = [{"level": "DATA_PLANE_VERIFIED_LOCAL", "evidence_key": "pr02/pr03/pr20",
                     "run_id": proofs[key]["run_id"], "proves": "operações de dados verificadas no emulador"}, *rows]
        local_data = key in proofs or any(r["level"] == "DATA_PLANE_VERIFIED_LOCAL" for r in rows)
        row["runtime_status"] = "DATA_PLANE_VERIFIED_LOCAL" if local_data else "NOT_VERIFIED"
        if key in proofs:
            row["evidence"] = proofs[key]
        order = list(PROOF_LEVELS)
        row["proof_level"] = min((r["level"] for r in rows), key=order.index) if rows else "NOT_VERIFIED"
        row["proofs"] = rows
    return {"schema_version": 1, "source_version": version, "canonical": version == "v2",
            "source_sha256": SOURCES[version][1], "capabilities_sha256": SOURCES["capabilities"][1],
            "services": sorted(services.values(), key=lambda row: row["id"]),
            "capabilities": sorted(capabilities.values(), key=lambda row: row["id"]),
            "relations": relations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("preview", "import", "list", "current"))
    parser.add_argument("--preview", action="store_true", help="list the historical preview")
    parser.add_argument("--provider", choices=PROVIDERS, help="filter list by provider")
    parser.add_argument("--verified", action="store_true", help="list services with validated local evidence")
    args = parser.parse_args()
    if args.command != "list" and (args.preview or args.provider or args.verified):
        parser.error("filters apply only to list")
    try:
        historical = args.command == "preview" or args.preview
        current = args.command == "current"
        path = REGISTRY / ("catalog-v1-current.json" if current else "preview-v1.json" if historical
                           else "catalog-v2.json")
        if not safe_tree_path(path, ROOT):
            raise ValueError("linked catalog output")
        if args.command == "list":
            payload = read_json(path)
            output = [row for row in payload["services"]
                      if (args.provider is None or row["provider"] == args.provider)
                      and (not args.verified or row["runtime_status"] == "DATA_PLANE_VERIFIED_LOCAL")]
        else:
            payload = build("v1" if historical or current else "v2")
            atomic_json(path, payload)
            output = {"canonical": payload["canonical"], "services": len(payload["services"]),
                      "capabilities": len(payload["capabilities"]), "relations": len(payload["relations"]),
                      "runtime_status": dict(Counter(row["runtime_status"] for row in payload["services"])),
                      "proof_level": dict(Counter(row["proof_level"] for row in payload["services"])),
                      "sha256": sha256(path.read_bytes()).hexdigest(),
                      "artifact": path.relative_to(ROOT).as_posix()}
        print(json.dumps(output, indent=2))
    except FileNotFoundError as error:
        parser.exit(2, f"catalog blocked: {error}\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"catalog rejected: {error}\n")


if __name__ == "__main__":
    main()
