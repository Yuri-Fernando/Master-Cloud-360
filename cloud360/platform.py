"""Cloud 360 platform core: module registry and read views for the dashboard and MCP tools.

Views only read the versioned registry, the evidence index and pinned private artifacts.
They never start labs or scan disks on a request.
"""

from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "cloud360/platform_modules.json"
INDEX = ROOT / "docs/evidence/cloud360/index.json"
MARKET = ROOT / "docs/market/CLOUD360_MARKET_MATRIX.json"
STORAGE_REPORT = ROOT / "_private/cloud360/storage/report.json"
STATUSES = ("PLANNED", "DOCUMENTED", "NOT_IMPLEMENTED", "MOCKED", "STUBBED", "EMULATOR_API", "LOCAL_RUNTIME",
            "LOCALLY_TESTED", "CONTRACT_TESTED", "E2E_VALIDATED", "AWS_REAL_HISTORICAL",
            "REAL_CONNECTION_PENDING", "BLOCKED", "NOT_SUPPORTED")
ENVIRONMENTS = ("LOCAL", "FLOCI_AWS", "FLOCI_AZURE", "FLOCI_GCP", "FLOCI_OCI", "CLOUD_REAL_DISCONNECTED",
                "CLOUD_REAL_CONNECTED", "HISTORICAL_EVIDENCE")
LIMIT = 4 * 1024 * 1024
DATA_NATURES = ("real", "synthetic", "not_applicable")
ENVIRONMENT_LABELS = {"LOCAL": "local", "FLOCI_AWS": "Floci AWS", "FLOCI_AZURE": "Floci Azure", "FLOCI_GCP": "Floci GCP",
                      "FLOCI_OCI": "Floci OCI", "CLOUD_REAL_CONNECTED": "nuvem real ativa",
                      "CLOUD_REAL_DISCONNECTED": "nuvem real desligada", "HISTORICAL_EVIDENCE": "evidência histórica"}


def module_class(module):
    """The same six classes as the Nuvens section; a switched-off or emulated module is never ACTIVE_REAL."""
    envs = set(module.get("environments", ["LOCAL"]))
    if "CLOUD_REAL_CONNECTED" in envs:
        return "ACTIVE_REAL"
    if "CLOUD_REAL_DISCONNECTED" in envs and module["status"] in ("E2E_VALIDATED", "LOCAL_RUNTIME"):
        return "OFF_AFTER_VALIDATION"
    if "HISTORICAL_EVIDENCE" in envs or module["status"] == "AWS_REAL_HISTORICAL":
        return "HISTORICAL_EVIDENCE"
    if module["status"] == "EMULATOR_API":
        return "EMULATED"
    if module.get("data") == "synthetic":
        return "SIMULATED"
    return "ON_DEMAND"


def read_json(path, expected_sha=None):
    data = Path(path).read_bytes()
    if len(data) > LIMIT:
        raise ValueError("artifact exceeds the platform size limit")
    if expected_sha is not None and sha256(data).hexdigest() != expected_sha:
        raise ValueError(f"unexpected SHA-256 for {Path(path).name}")
    return json.loads(data.decode("utf-8-sig"))


def load_registry(path=MODULES):
    registry = read_json(path)
    layers = set(registry["layers"])
    capability_ids = {row["id"] for row in registry["capability_extensions"]}
    seen = set()
    for module in registry["modules"]:
        key = module["id"]
        if not re.fullmatch(r"[a-z0-9_]{2,40}", key) or key in seen:
            raise ValueError(f"invalid or duplicate module id: {key}")
        seen.add(key)
        if module["layer"] not in layers:
            raise ValueError(f"{key}: unknown layer {module['layer']}")
        if module["status"] not in STATUSES:
            raise ValueError(f"{key}: unknown status {module['status']}")
        for capability in module["capabilities"]:
            if not (re.fullmatch(r"CLOUD-[0-9]{3}", capability) or capability in capability_ids):
                raise ValueError(f"{key}: unknown capability {capability}")
        if any(env not in ENVIRONMENTS for env in module.get("environments", ["LOCAL"])):
            raise ValueError(f"{key}: unknown environment")
        if module.get("data", "not_applicable") not in DATA_NATURES:
            raise ValueError(f"{key}: unknown data nature")
        for field in ("code", "api", "mcp_tools", "metrics", "evidence", "tests", "depends_on"):
            if not isinstance(module.get(field), list):
                raise ValueError(f"{key}: {field} must be a list")
    for module in registry["modules"]:
        missing = set(module["depends_on"]) - seen
        if missing:
            raise ValueError(f"{module['id']}: unknown dependencies {sorted(missing)}")
    return registry


def modules_view():
    registry = load_registry()
    by_layer, by_status, by_class, by_env = {}, {}, {}, {}
    rows = []
    for module in registry["modules"]:
        by_layer.setdefault(module["layer"], []).append(module["id"])
        by_status[module["status"]] = by_status.get(module["status"], 0) + 1
        envs = module.get("environments", ["LOCAL"])
        cls = module_class(module)
        by_class[cls] = by_class.get(cls, 0) + 1
        for env in envs:
            by_env[env] = by_env.get(env, 0) + 1
        rows.append({**{key: module[key] for key in ("id", "name", "layer", "status", "capabilities", "api",
                                                     "mcp_tools", "evidence", "depends_on")},
                     "environments": envs, "data": module.get("data", "not_applicable"), "classification": cls})
    return {"modules": rows, "layers": {layer: by_layer.get(layer, []) for layer in registry["layers"]},
            "status_counts": by_status, "class_counts": by_class, "environment_counts": by_env,
            "environment_labels": ENVIRONMENT_LABELS, "capability_extensions": registry["capability_extensions"],
            "environment": "MIXED" if set(by_env) - {"LOCAL"} else "LOCAL", "environments": list(ENVIRONMENTS)}


def topology_view():
    """Dependency graph of platform modules (nodes and edges) for the Cloud Topology screen."""
    registry = load_registry()
    nodes = [{"id": module["id"], "layer": module["layer"], "status": module["status"],
              "classification": module_class(module)}
             for module in registry["modules"]]
    edges = [{"from": module["id"], "to": dependency} for module in registry["modules"]
             for dependency in module["depends_on"]]
    return {"nodes": nodes, "edges": edges}


def _latest(index, stage, key):
    rows = index.get(stage, {}).get(key, [])
    return max(rows, key=lambda row: row["started_utc"]) if rows else None


def _artifact(ref, prefix):
    relative = Path(ref["artifact"])
    if relative.is_absolute() or ".." in relative.parts or relative.parts[:4] != ("_private", "cloud360", "evidence",
                                                                                     prefix):
        raise ValueError("evidence outside its stage directory")
    return read_json(ROOT / relative, ref["sha256"])


def _latest_keyed(index, prefix, stage):
    """Newest verified run among the index entries named ``<prefix>*`` (dated studies and reviews).
    Returns (state, run, ref); run is None unless the artifact is present and matches its SHA-256."""
    rows = [row for key in sorted(index) if key.startswith(prefix) and isinstance(index[key], dict)
            for row in index[key].get("runs", [])]
    if not rows:
        return "NO_EVIDENCE", None, None
    ref = max(rows, key=lambda row: row.get("finished_utc") or "")
    try:
        return "HISTORICAL_EVIDENCE", _artifact(ref, stage), ref
    except FileNotFoundError:
        return "EVIDENCE_MISSING", None, ref
    except ValueError:
        return "EVIDENCE_INVALID", None, ref


def rag_study_summary(index):
    state, run, ref = _latest_keyed(index, "rag_study_", "rag_study")
    if run is None:
        return {"state": state, "run_id": ref and ref["run_id"]}
    result = run["result"]
    sets = ("grounded", "independent", "known_items")
    return {"state": state, "run_id": run["run_id"], "status": run["status"], "corpus": result["corpus"],
            "decision": result["decision"], "bm25": {s: result["bm25"][s]["hit_at_3"] for s in sets},
            "variants": {name: {path: {s: row[path][s]["hit_at_3"] for s in sets} for path in ("vector", "hybrid")}
                         for name, row in result["variants"].items()},
            "evidence_sha256": ref["sha256"]}


def supply_chain_summary(index):
    state, run, ref = _latest_keyed(index, "supply_chain_", "supply_chain")
    if run is None:
        return {"state": state, "run_id": ref and ref["run_id"]}
    facts, licenses = run["facts"], {}
    for row in facts["images"].values():
        for family, count in row["license_classes"].items():
            licenses[family] = licenses.get(family, 0) + count
    return {"state": state, "run_id": run["run_id"], "status": run["status"], "services": facts["runtime"]["services"],
            "runtime_passing": facts["runtime"]["passing"], "images_with_sbom": len(facts["images"]),
            "license_components": licenses, "findings": run["findings"],
            "reduced_coverage": sorted(k for k, v in facts["images"].items()
                                       if not v.get("coverage", "os_and").startswith("os_and")),
            "evidence_sha256": ref["sha256"]}


def restore_summary(index):
    state, run, ref = _latest_keyed(index, "oracle_restore_", "oracle_restore")
    if run is None:
        return {"state": state, "run_id": ref and ref["run_id"]}
    return {"state": state, "run_id": run["run_id"], "status": run["status"], "passed": run["passed"],
            "total": run["total"], "finished_utc": run["finished_utc"], "touches_vps": run.get("touches_vps"),
            "checks": {row["name"]: row["status"] for row in run["checks"]}, "evidence_sha256": ref["sha256"]}


def observability_view(index=None):
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr15", "observability_runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr15")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING", "run_id": ref["run_id"]}
    except ValueError:
        return {"state": "EVIDENCE_INVALID", "run_id": ref["run_id"]}
    return {"state": "HISTORICAL_EVIDENCE", "environment": "LOCAL", "run_id": run["run_id"], "status": run["status"],
            "mode": run["mode"], "finished_utc": run["finished_utc"], "source_commit": run["source_commit"],
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "timing": run["facts"].get("timing"), "aiops": run["facts"].get("aiops"),
            "evidence_sha256": ref["sha256"]}


def aiops_view(index=None):
    index = index if index is not None else read_json(INDEX)
    ref = index.get("pr15", {}).get("aiops_evaluation")
    if not ref:
        return {"state": "NO_EVIDENCE"}
    try:
        report = _artifact(ref, "pr15")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    return {"state": "HISTORICAL_EVIDENCE", "scope": report["scope"], "scenarios": report["scenarios"],
            "best_detector": report["best_detector"], "improves_on_traditional": report["improves_on_traditional"],
            "detection": {name: {key: row[key] for key in ("family", "precision", "recall", "f1", "mttd_s")}
                          for name, row in report["detection"].items()},
            "rca": report["rca"], "forecast": {key: report["forecast"][key] for key in (
                "mean_mase", "best", "beats_naive", "saturation_warning_in_time_rate")},
            "evidence_sha256": ref["sha256"], "source_commit": ref.get("source_commit"),
            "real_vps": aiops_vps_view(index)}


def aiops_vps_view(index):
    """Latest AIOps runs over the real Oracle VPS (watch, outage drill, replay), from hashed evidence."""
    keys = sorted(key for key in index if key.startswith("aiops_vps_") and isinstance(index[key], dict))
    if not keys:
        return {"state": "NO_EVIDENCE"}
    entry, out = index[keys[-1]], {"state": "REAL_READ_ONLY", "evidence_key": keys[-1]}
    for kind in ("watch", "drill", "replay"):
        rows = [row for row in entry.get("runs", []) if row.get("kind") == kind]
        if not rows:
            continue
        ref = max(rows, key=lambda row: row.get("finished_utc", ""))
        try:
            run = read_json(ROOT / ref["artifact"], ref["sha256"])
        except (OSError, ValueError, KeyError):
            out[kind] = {"state": "EVIDENCE_MISSING", "run_id": ref.get("run_id")}
            continue
        row = {"run_id": run["run_id"], "status": run["status"], "finished_utc": run.get("finished_utc"),
               "checks": {c["name"]: c["status"] for c in run.get("checks", [])}}
        if kind == "watch":
            row.update(latest=run.get("latest"), anomalous=[k for k, f in run.get("findings", {}).items()
                                                            if f.get("state") == "anomalous"],
                       forecasts={k: v.get("risk") for k, v in run.get("forecasts", {}).items()
                                  if isinstance(v, dict) and "risk" in v},
                       decisions=run.get("decisions", []), scope=run.get("scope"))
        elif kind == "drill":
            row.update(measured=run.get("measured"), timeline=[{k: e[k] for k in ("event", "t_s")}
                                                               for e in run.get("timeline", [])])
        else:
            row.update(top_hypothesis=run.get("top_hypothesis"), symptoms=run.get("symptoms"), of=run.get("of"))
        out[kind] = row
    return out


def mlops_view(index=None):
    """Latest Lab E registry proof: champion, gate, refusals, rollback drill and drift (no coefficients)."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr21", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr21")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    facts = run["facts"]
    gate = facts.get("gate_v1_1_0", {})
    audit = facts.get("audit_log", [])
    champion = next((row["version"] for row in reversed(audit) if row["event"] in ("promoted", "rolled_back")), None)
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "champion": champion, "real_model": facts.get("real_model"),
            "gate": {key: gate.get(key) for key in ("version", "passed", "reasons")} | {
                "candidate_auc": (gate.get("candidate") or {}).get("auc"),
                "champion_auc": (gate.get("champion") or {}).get("auc")},
            "refusals": sorted(row["detail"].get("reason") for row in audit if row["event"] == "rejected"),
            "events": {name: sum(row["event"] == name for row in audit) for name in sorted({r["event"] for r in audit})},
            "drift": {name: {"status": report["status"], "max_psi": report["max_psi"]}
                      for name, report in facts.get("drift", {}).items()},
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def loadbalancer_view(index=None):
    """Latest PR-22 balancer proof: distribution, single versus balanced load, failover and drain."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr22", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr22")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    facts = run["facts"]
    keys = ("requests", "rps", "failed_rate", "p95_ms", "ok", "shed_503")
    comparison = facts.get("comparison", {})
    failover = facts.get("failover", {})
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "image": facts.get("image"), "replicas": 3, "algorithm": "roundrobin",
            "distribution": facts.get("distribution", {}).get("per_replica"),
            "comparison": {"vus": comparison.get("vus"), "duration_s": comparison.get("duration_s"),
                           "goodput_ratio": comparison.get("goodput_ratio"),
                           **{name: {key: (comparison.get(name) or {}).get(key) for key in keys}
                              for name in ("single_replica", "three_replicas_haproxy")}},
            "failover": {"down_detection_s": failover.get("down_detection_s"), "rejoin_s": failover.get("rejoin_s"),
                         "failed_rate": (failover.get("k6") or {}).get("failed_rate"),
                         "requests": (failover.get("k6") or {}).get("requests")},
            "drain": facts.get("drain"),
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def tenants_view(index=None):
    """Latest PR-23 multi-tenant proof: quota per plan, noisy neighbour and metering."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr23", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr23")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    facts = run["facts"]
    neighbour = facts.get("noisy_neighbour", {})

    def victim(key):
        row = (neighbour.get(key) or {}).get("victim", {}) if key != "victim_alone" else neighbour.get(key) or {}
        return {name: row.get(name) for name in ("p95_ms", "failed_rate", "ok", "quota_429")}

    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "plans": {tenant: {key: row.get(key) for key in ("quota_rps", "admitted_rps", "ok", "quota_429")}
                      for tenant, row in facts.get("quotas", {}).items()},
            "noisy_neighbour": {"victim_rate_rps": neighbour.get("victim_rate_rps"),
                                "flood_vus": neighbour.get("flood_vus"),
                                "victim_alone": victim("victim_alone"), "without_quota": victim("without_quota"),
                                "with_quota": victim("with_quota")},
            "metering": facts.get("metering"),
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def storage_view():
    try:
        report = read_json(STORAGE_REPORT)
    except FileNotFoundError:
        return {"state": "NO_REPORT", "hint": "run tools/storage_manager.py report"}
    except ValueError:
        return {"state": "REPORT_INVALID"}
    pool = report.get("jarvis_pool", {})
    return {"state": "REPORT", "generated_utc": report["generated_utc"], "disks": report["disks"],
            "docker": report["docker"], "jarvis_pool": {key: pool.get(key) for key in (
                "path", "repos", "budget_gb", "measured_gb", "budget_remaining_gb", "complete")},
            "duplicates": len(report.get("duplicates", {})),
            "lab_profiles": {name: {"mem_limit_mib": row.get("mem_limit_mib"),
                                    "uncached_images": [image for image, size in row.get("images", {}).items()
                                                        if size == "NOT_CACHED"]}
                             for name, row in report.get("lab_profiles", {}).items() if isinstance(row, dict)
                             and "images" in row},
            "policy": report.get("policy")}


def rag_view(index=None):
    """Latest PR-24 governed RAG proof: retrieval quality per backend, boundaries, refusals and audit.

    Only aggregates and reasons are exposed: answer texts stay in the private evidence."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr24", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr24")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    facts = run["facts"]
    backends = {name[len("grounded_"):]: {key: facts[name].get(key)
                                         for key in ("hit_at_3", "answer_accuracy", "latency_ms_p50", "latency_ms_max", "answered")}
                for name in sorted(facts) if name.startswith("grounded_")}
    for name, row in backends.items():
        row["cases"] = len(facts[f"grounded_{name}"].get("cases", {}))
        row["wrong_answers"] = len(facts[f"grounded_{name}"].get("wrong_answers", []))
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"], "llm": run.get("llm"),
            "corpus": facts.get("corpus"), "backends": backends,
            "omnimind_backend": facts.get("omnimind_backend"),
            "boundary_refusal": ((facts.get("tenant_boundary") or {}).get("tenant_a_asking") or {}).get("refused"),
            "poisoned_quarantined": len((facts.get("poisoned") or {}).get("quarantined") or []),
            "pii_redactions": (facts.get("pii_redaction") or {}).get("redactions"),
            "refusals": facts.get("refusals"), "audit": facts.get("audit"),
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "retrieval_study": rag_study_summary(index),
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def chaos_view(index=None):
    """Latest PR-25 chaos proof: bounded experiments, recovery times and the backup drill RPO/RTO."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr25", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr25")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    experiments = {}
    for name, row in run["facts"].get("experiments", {}).items():
        measured = row.get("measured") or {}
        experiments[name] = {
            "status": row.get("status"), "hypothesis": row.get("hypothesis"), "targets": row.get("targets"),
            "max_seconds": row.get("max_seconds"), "rolled_back_after_s": row.get("rolled_back_after_s"),
            "recovered_after_rollback_s": (row.get("recovered") or {}).get("after_rollback_s"),
            "measured": {key: measured.get(key) for key in (
                "recovery_s", "max_attempt_gap_s", "acknowledged", "committed_without_ack", "rto_s", "rpo_s",
                "lost_rows", "backups", "backup_interval_s", "neighbour_checks", "neighbour_healthy")
                if key in measured}}
        if "lost_acknowledged" in measured:
            experiments[name]["measured"]["lost_acknowledged_count"] = len(measured["lost_acknowledged"])
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "experiments": experiments, "rpo_comparison": run["facts"].get("rpo_comparison"),
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def finops_view(index=None):
    """Latest PR-26 FinOps proof: measured usage and hypothetical list-price estimates (billed cost 0)."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr26", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr26")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    report = run["facts"].get("report") or {}
    keys = ("cost", "cost_per_million_inferences", "tasks", "vcpu", "gb", "memory_mb", "billed_ms")
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "billed_cost_brl": 0, "basis": report.get("basis"), "measured": report.get("measured"),
            "projection": report.get("projection"),
            "architectures": {name: {key: row.get(key) for key in keys if key in row}
                              for name, row in (report.get("architectures") or {}).items()},
            "tenants": report.get("tenants"), "waste": report.get("waste"),
            "breakeven_rps_vs_right_sized": report.get("breakeven_rps_vs_right_sized"),
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def aws_data_view(index=None):
    """Latest PR-31 proof: SQS and DynamoDB operations on Floci AWS through boto3."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr31", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr31")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    operations = {row["name"]: {"status": row["status"], "ms": row.get("ms")} for row in run["checks"]}
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"], "image": run.get("image"),
            "operations": operations,
            "sqs": sorted(name for name in operations if name.startswith("sqs_")),
            "dynamodb": sorted(name for name in operations if name.startswith("dynamodb_")),
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def image_scan_view(index=None):
    """Latest PR-32 proof: offline vulnerability scan of the pinned lab images."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr32", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr32")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    images = run["facts"].get("images", {})
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"], "scanner": run.get("scanner"),
            "vulnerability_db": run["facts"].get("vulnerability_db"), "summary": run["facts"].get("summary"),
            "images": {name: {k: row.get(k) for k in ("counts", "fixable", "critical_fixable_total", "os", "eosl",
                                                       "recommendation")} for name, row in sorted(images.items())},
            "supply_chain": supply_chain_summary(index), "backup_restore": restore_summary(index),
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def clouds_view(account=None):
    """Live clouds per account: stacks the deploy proofs left running (read-only, masked)."""
    from cloud360 import clouds

    return clouds.view(account)


def drift_view(index=None):
    """Latest PR-34 proof: ADWIN against Page-Hinkley on synthetic drift and in the incident evaluation."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr34", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr34")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "thresholds": run.get("thresholds"), "comparison": run["facts"].get("comparison"),
            "drift": run["facts"].get("drift"), "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def aiops_study_view(index=None):
    """Latest AIOps consolidation study (REAUDITORIA 5): synthetic comparisons plus verified real and local evidence."""
    index = index if index is not None else read_json(INDEX)
    keys = sorted(key for key in index if key.startswith("aiops_study_") and isinstance(index[key], dict))
    rows = [row for key in keys for row in index[key].get("runs", [])]
    if not rows:
        return {"state": "NO_EVIDENCE"}
    ref = max(rows, key=lambda row: row.get("finished_utc", ""))
    try:
        run = _artifact(ref, "aiops_study")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING", "run_id": ref["run_id"]}
    except ValueError:
        return {"state": "EVIDENCE_INVALID", "run_id": ref["run_id"]}
    result = run["result"]
    floor, incidents, fc = result["floor"], result["incidents"], result["forecast"]
    policies = [{"policy": name, "family": floor["policies"][name]["family"],
                 **{key: floor["policies"][name]["actionable"][key] for key in (
                     "f1", "recall", "precision", "false_alarms_per_1000_points", "mttd_steps_mean")},
                 "anomaly_recall": floor["policies"][name]["anomaly"]["recall"],
                 "cost_ms_per_1000_points": floor["policies"][name]["cost_ms_per_1000_points"]}
                for name in floor["ranking_actionable"]]
    drill = next((row for row in result["drills"]["drills"] if row.get("decomposition")), None)
    return {"state": "HISTORICAL_EVIDENCE", "environment": "SYNTHETIC_AND_EVIDENCE", "run_id": run["run_id"],
            "status": run["status"], "finished_utc": run["finished_utc"], "source_commit": run["source_commit"],
            "scope": run["scope"], "checks": {row["name"]: row["status"] for row in run["checks"]},
            "findings": run["findings"],
            "floor": {"series": floor["series"], "seed_offset": floor["seed_offset"], "best": floor["best_actionable"],
                      "deployed": floor["deployed_rule"], "previous": floor["previous_rule"],
                      "deployed_vs_previous_f1": floor["deployed_vs_previous_f1"], "policies": policies},
            "incidents": {"scenarios": incidents["scenarios"], "runs": incidents["runs"], "totals": incidents["totals"],
                          "per_scenario": {name: {method: {key: row[method].get(key) for key in (
                              "detection_rate", "rca_top1", "rca_top3", "false_declarations")}
                              for method in row} for name, row in incidents["per_scenario"].items()}},
            "forecast": {"split": fc["split"], "best_by_family": {name: row["best_by_mase"]
                                                                  for name, row in fc["accuracy"].items()},
                         "saturation_lead": {model: {key: row[key] for key in (
                             "warned_in_time_rate", "median_abs_error_steps", "false_warning_rate")}
                             for model, row in fc["saturation_lead"].items()}},
            "drill": {"run_id": drill["run_id"], "after_stop_s": drill["after_stop_s"],
                      **drill["decomposition"]} if drill else None,
            "local_evidence": {name: {"pass": group["pass"], "total": group["total"]}
                               for name, group in result["local_evidence"]["groups"].items()},
            "not_measured": result["not_measured"], "evidence_sha256": ref["sha256"]}


def ci_view(index=None):
    """Latest PR-30 CI run: the gates of tools/ci.py on a clean copy of the commit."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr30", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr30")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    gates = {row["name"]: {key: row.get(key) for key in ("status", "ran", "skipped", "reason", "broken")
                           if row.get(key) is not None} for row in run["checks"]}
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "workflow": ".github/workflows/cloud360-ci.yml", "python": run.get("python"), "gates": gates,
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def k8s_view(index=None):
    """Latest PR-29 k3s proof: rollout, held bad rollout + undo, self-healing, drift and HPA."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr29", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr29")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    facts = run["facts"]
    autoscaling = facts.get("autoscaling") or {}
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "cluster": {"distribution": "k3s v1.34.13 (single node, disposable)", "ready_s": facts.get("cluster_ready_s"),
                        "deploy_s": facts.get("deploy_s")},
            "rolling_update": facts.get("rolling_update"), "bad_rollout": facts.get("bad_rollout"),
            "self_healing": facts.get("self_healing"), "drift": facts.get("drift"),
            "autoscaling": {key: autoscaling.get(key) for key in ("peak_ready", "scale_out_after_s", "samples")},
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def _sweep_summary(index, key, prefix):
    """Newest run of a sweep entry, verified against its SHA-256; counts only (the rows live in the artifact)."""
    rows = [row for row in index.get(key, {}).get("runs", []) if isinstance(row, dict)]
    if not rows:
        return {"state": "NO_EVIDENCE"}
    ref = max(rows, key=lambda row: str(row.get("finished_utc", "")))
    try:
        run = _artifact(ref, prefix)
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING", "run_id": ref["run_id"]}
    except ValueError:
        return {"state": "EVIDENCE_INVALID", "run_id": ref["run_id"]}
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "counts": run["counts"], "by_provider": run.get("by_provider"),
            "images": run.get("images") or {"aws": run.get("image")},
            "unsupported": {k: v.get("error_code") for k, v in run["services"].items() if v["level"] == "UNSUPPORTED"},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def coverage_view(index=None):
    """Canonical catalog v2 coverage: level per provider and category, and why each unproven service stays so."""
    from cloud360 import catalog, coverage
    index = index if index is not None else read_json(INDEX)
    ref = index.get("catalog_v2")
    if not ref:
        return {"state": "NO_EVIDENCE"}
    try:
        payload = catalog.read_json(catalog.REGISTRY / "catalog-v2.json", ref["sha256"])
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    data = coverage.report(payload)
    return {"state": "HISTORICAL_EVIDENCE", "catalog_sha256": ref["sha256"], "source_sha256": data["source_sha256"],
            "services": data["services"], "proven": data["proven"], "unproven": data["unproven"],
            "proof_level": data["proof_level"], "levels": catalog.PROOF_LEVELS,
            "by_provider": data["by_provider"], "by_category": data["by_category"], "by_tier": data["by_tier"],
            "unproven_by_category": data["unproven_by_category"],
            "categories": {k: {"meaning": v[0], "would_unlock": v[1]} for k, v in coverage.CATEGORIES.items()},
            "unproven_rows": data["unproven_rows"],
            "consistent": not data["missing_justification"] and not data["stale_justification"],
            "baseline": ref.get("baseline"),
            "sweeps": {"aws": _sweep_summary(index, "floci_sweep_2026_12_08", "floci_sweep"),
                       "multicloud": _sweep_summary(index, "floci_multicloud_2026_12_08", "floci_multicloud")}}


def market_view(index=None):
    """Latest PR-28 market matrix proof plus the committed matrix summary (selection of 10 postings, not a census)."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr28", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr28")
        matrix = read_json(MARKET, run["facts"]["matrix_sha256"])
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "sample": {key: matrix["sample"][key] for key in ("collected_on", "sample_size", "method", "limitations")},
            "families_in_sample": matrix["families_in_sample"],
            "families_not_in_sample": matrix["families_not_in_sample"],
            "summary": matrix["summary"], "next_up": matrix["next_up"],
            "rows": [{key: row[key] for key in ("id", "capability", "tier", "level", "score")}
                     | {"demand": row["demand"]["count"], "companies": row["demand"]["companies"]}
                     for row in matrix["rows"]],
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def bi_view(index=None):
    """Latest PR-27 BI proof: Grafana dashboard over schema bi, panel row counts and SQL recommendations."""
    index = index if index is not None else read_json(INDEX)
    ref = _latest(index, "pr27", "runs")
    if ref is None:
        return {"state": "NO_EVIDENCE"}
    try:
        run = _artifact(ref, "pr27")
    except FileNotFoundError:
        return {"state": "EVIDENCE_MISSING"}
    except ValueError:
        return {"state": "EVIDENCE_INVALID"}
    facts = run["facts"]
    panels = facts.get("panels") or {}
    recommendations = (panels.get("Recomendações calculadas em SQL") or {}).get("sample") or []
    return {"state": "HISTORICAL_EVIDENCE", "status": run["status"], "run_id": run["run_id"],
            "dashboard": {"uid": "cloud360-bi", "url": "http://127.0.0.1:13000/d/cloud360-bi",
                          "panels": {title: row.get("rows") for title, row in panels.items()}},
            "rows_loaded": facts.get("rows"), "sources": facts.get("sources"),
            "reconciliation": facts.get("reconciliation"),
            "recommendations": [row.get("Recomendação") for row in recommendations],
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def credit_risk_view(index=None):
    """Latest Credit Risk Lifecycle Lab proof: scenario statuses, champion scope, monitoring windows, audit chain.

    Read-only. Two objects are kept apart: the public RiskCredit champion (offline evaluation only, approval
    PendingManualApproval) and the synthetic lab-scorecard family (the only one served, approved and rolled back)."""
    index = index if index is not None else read_json(INDEX)
    state, run, ref = _latest_keyed(index, "credit_risk_", "credit_risk")
    if run is None:
        return {"state": state}
    champion = run.get("champion") or {}
    windows = [{"current_months": w["current_months"], "as_of_month": w["as_of_month"], "n": w["n"],
                "stability": w["stability"]["level"], "score_psi": round(w["stability"]["score_psi"], 4),
                "performance": w["performance"]["status"], "action": w["action"]} for w in run.get("windows", [])]
    return {"state": state, "status": run["status"], "run_id": run["run_id"], "data": "synthetic + public UCI",
            "champion": {"model_version": champion.get("model_version"), "approval_status": champion.get("approval_status"),
                         "scope": "OFFLINE_EVALUATION_ONLY", "target": "default next month (UCI Taiwan 2005)",
                         "model_sha256": (champion.get("hashes") or {}).get("model_json")},
            "lab_family": {"name": "lab-scorecard", "target": "default_12m", "horizon_months": 12},
            "scenarios": [{key: row.get(key) for key in ("id", "title", "status", "conclusion")} for row in run["results"]],
            "windows": windows,
            "audit": [{"event": e["event"], "version": e.get("version")} for e in run.get("audit", [])],
            "plots": run.get("plots", []),
            "checks": {row["name"]: row["status"] for row in run["checks"]},
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"]}


def de_lab_view(index=None):
    """Latest Azure & Databricks Engineering Lab proof: one row per stage with its execution level.

    Read-only. Every stage ran locally (Spark/Delta in a --network none container, ADF/Workflows by local
    equivalents, Unity Catalog by a mock client, NoSQL by an OSS equivalent); no Azure, Databricks or AWS spend."""
    index = index if index is not None else read_json(INDEX)
    state, run, ref = _latest_keyed(index, "de_lab_proof_", "de_lab")
    if run is None:
        return {"state": state}
    stages = []
    for row in run.get("stages", []):
        checks = {k: v for k, v in ((row.get("result") or {}).get("checks") or {}).items() if isinstance(v, bool)}
        stages.append({"name": row["name"], "level": row["level"], "status": row["status"], "wall_s": row["wall_s"],
                       "checks_passed": sum(checks.values()), "checks_total": len(checks)})
    return {"state": state, "status": run["status"], "run_id": run["run_id"], "scale": run.get("scale"),
            "real_cloud_spend_brl": run.get("real_cloud_spend_brl", 0), "network": run.get("network"),
            "failed_stages": run.get("failed_stages", []), "stages": stages,
            "levels": sorted({row["level"] for row in stages}),
            "evidence_sha256": ref["sha256"], "source_commit": run["source_commit"],
            "azure_real": azure_real_summary(index)}


def azure_real_summary(index):
    """The owner-authorised REAL Azure session (Databricks + Unity Catalog + ADF), kept apart from the local proof."""
    state, run, ref = _latest_keyed(index, "azure_real_", "azure_real")
    if run is None:
        return {"state": state}
    return {"state": state, "status": run["status"], "execution_level": run.get("execution_level"),
            "environment_state": run.get("environment_state"), "region": run.get("region"),
            "subscription": {k: run["subscription"].get(k) for k in ("offer", "spending_limit", "billing_currency")},
            "attempts": [{k: a.get(k) for k in ("label", "node", "status", "setup_s", "execution_s", "checks",
                                                 "concurrent_retries", "spark_version", "lesson")} for a in run["attempts"]],
            "adf": run.get("adf"), "unity_catalog": run.get("unity_catalog"), "resources": run.get("resources"),
            "cost": run.get("cost"), "findings": run.get("findings"), "replicate": run.get("replicate"),
            "destroy": run.get("destroy"), "evidence_sha256": ref["sha256"]}