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
    for key, row in services.items():
        row["runtime_status"] = "DATA_PLANE_VERIFIED_LOCAL" if key in proofs else "NOT_VERIFIED"
        if key in proofs:
            row["evidence"] = proofs[key]
    return {"schema_version": 1, "source_version": version, "canonical": version == "v2",
            "source_sha256": SOURCES[version][1], "capabilities_sha256": SOURCES["capabilities"][1],
            "services": sorted(services.values(), key=lambda row: row["id"]),
            "capabilities": sorted(capabilities.values(), key=lambda row: row["id"]),
            "relations": relations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("preview", "import", "list"))
    parser.add_argument("--preview", action="store_true", help="list the historical preview")
    parser.add_argument("--provider", choices=PROVIDERS, help="filter list by provider")
    parser.add_argument("--verified", action="store_true", help="list services with validated local evidence")
    args = parser.parse_args()
    if args.command != "list" and (args.preview or args.provider or args.verified):
        parser.error("filters apply only to list")
    try:
        historical = args.command == "preview" or args.preview
        path = REGISTRY / ("preview-v1.json" if historical else "catalog-v2.json")
        if not safe_tree_path(path, ROOT):
            raise ValueError("linked catalog output")
        if args.command == "list":
            payload = read_json(path)
            output = [row for row in payload["services"]
                      if (args.provider is None or row["provider"] == args.provider)
                      and (not args.verified or row["runtime_status"] == "DATA_PLANE_VERIFIED_LOCAL")]
        else:
            payload = build("v1" if historical else "v2")
            atomic_json(path, payload)
            output = {"canonical": payload["canonical"], "services": len(payload["services"]),
                      "capabilities": len(payload["capabilities"]), "relations": len(payload["relations"]),
                      "runtime_status": dict(Counter(row["runtime_status"] for row in payload["services"])),
                      "artifact": path.relative_to(ROOT).as_posix()}
        print(json.dumps(output, indent=2))
    except FileNotFoundError as error:
        parser.exit(2, f"catalog blocked: {error}\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"catalog rejected: {error}\n")


if __name__ == "__main__":
    main()
