"""Consolidate the real Azure session into one evidence record (private) and one sanitized public summary.

    py -3.10 -m cloud360.azure_real.session_record [--state ACTIVE|DESTROYED_VERIFIED]

Inputs (private, gitignored): _private/cloud360/azure/{inspection.json, runs/*.json, exports/*.json}.
Outputs: _private/cloud360/evidence/azure_real/<run_id>.json (indexed) and docs/labs/de_lab/AZURE_REAL_RESULTS.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "_private/cloud360/azure"
EVIDENCE = ROOT / "_private/cloud360/evidence/azure_real"
PUBLIC = ROOT / "docs/labs/de_lab/AZURE_REAL_RESULTS.json"
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
HOST = re.compile(r"adb-\d+\.\d+\.azuredatabricks\.net")

# Job attempts of the first session, in order, with what each one taught (facts from the run records).
ATTEMPTS = [
    ("pilot_run1.json", "job_direct_1", "Standard_D4ds_v5", "SkuNotAvailable / stockout: v5 series not offered to Free Trial in eastus"),
    ("pilot_run2.json", "job_direct_2", "Standard_D4ds_v4", "DELTA_CONCURRENT_WRITE: DBR auto compaction committed between read and write"),
    ("pilot_run3.json", "job_direct_3", "Standard_D4ds_v4", "same conflict: session conf does not govern UC managed tables; table property does"),
    ("pilot_run4.json", "job_direct_4", "Standard_D4ds_v4", "table property off + bounded idempotent retry: PASS (1 retry on RESTORE)"),
    ("adf_job_run1.json", "adf_triggered_1", "Standard_D4ds_v4", "ADF DatabricksJob activity via managed identity: PASS, 0 retries"),
]


def scrub(obj):
    text = json.dumps(obj, default=str)
    text = HOST.sub("<workspace-host>", EMAIL.sub("<email>", GUID.sub("<id>", text)))
    return json.loads(text)


def load(name):
    p = SRC / "runs" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="ACTIVE", choices=["ACTIVE", "DESTROYED_VERIFIED"])
    args = ap.parse_args(argv)
    inspection = json.loads((SRC / "inspection.json").read_text(encoding="utf-8"))["subscriptions"][0]
    exports = sorted((SRC / "exports").glob("azure_export_*.json"))
    destroys = sorted((SRC / "exports").glob("azure_destroy_*.json"))
    export = json.loads(exports[-1].read_text(encoding="utf-8")) if exports else {}
    destroy = json.loads(destroys[-1].read_text(encoding="utf-8")) if destroys else None
    attempts = []
    for file, label, node, lesson in ATTEMPTS:
        r = load(file)
        if r is None:
            continue
        res = r.get("result") or {}
        attempts.append({"label": label, "node": node, "status": "PASS" if res.get("ok") else "FAIL",
                         "life_cycle": (r.get("state") or {}).get("life_cycle_state"), "result_state": (r.get("state") or {}).get("result_state"),
                         "setup_s": round((r.get("setup_ms") or 0) / 1000), "execution_s": round((r.get("execution_ms") or 0) / 1000),
                         "checks": res.get("checks", {}), "filter": res.get("filter"), "recovery": {k: v for k, v in (res.get("recovery") or {}).items() if k != "history"},
                         "concurrent_retries": len(res.get("concurrent_retries", [])), "timings_s": res.get("timings_s"),
                         "spark_version": res.get("spark_version"), "lesson": lesson})
    adf = load("adf_run1.json") or {}
    vm_s = sum(a["setup_s"] + a["execution_s"] for a in attempts if a["node"].endswith("v4"))
    uc_tables = (export.get("databricks") or {}).get("uc_tables", [])
    passed = [a for a in attempts if a["status"] == "PASS"]
    record = {
        "run_id": "azure-real-2026-12-09", "status": "PASS" if passed and adf.get("status") == "Succeeded" else "FAIL",
        "started_utc": "2026-12-09T13:30:00+00:00", "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_commit": None, "worktree_dirty": True, "execution_level": "REAL_AZURE",
        "environment_state": args.state,
        "subscription": {"offer": inspection.get("quotaId"), "spending_limit": inspection.get("spendingLimit"),
                         "credit_brl_reported_by_owner": 1173.99, "credit_expires": "2027-01-06", "billing_currency": "BRL"},
        "region": "eastus",
        "resources": [{"type": r["type"], "name": re.sub(r"[a-z]{5}$", "*", r["name"]) if r["name"].startswith(("stc360", "adf-c360")) else r["name"]}
                      for r in export.get("resources", [])],
        "managed_resources": [m["type"] for m in export.get("managed_resources", [])],
        "unity_catalog": {"metastore_region": ((export.get("databricks") or {}).get("metastore") or {}).get("region"),
                          "catalogs": (export.get("databricks") or {}).get("catalogs"),
                          "tables": [{"name": t["name"], "type": t["type"], "format": t["format"],
                                      "autocompact": t["properties"].get("delta.autoOptimize.autoCompact"),
                                      "grants": [{"principal": g.get("principal"), "privileges": g.get("privileges")} for g in t.get("grants", [])]}
                                     for t in uc_tables]},
        "attempts": attempts,
        "adf": {"pipeline": "pl_c360_medallion", "status": adf.get("status"), "duration_s": round((adf.get("duration_ms") or 0) / 1000),
                "activities": [{"name": a["name"], "type": a["type"], "status": a["status"], "duration_s": round((a.get("duration_ms") or 0) / 1000)}
                               for a in adf.get("activities", [])],
                "auth": "managed identity (Contributor on the workspace scope only)", "trigger": "none (manual run)"},
        "cost": {"estimated_usd": round(vm_s / 3600 * (0.226 + 0.30) + 0.07, 2), "vm_and_dbu_seconds": vm_s,
                 "basis": "list price D4ds_v4 US$0.226/h + Jobs DBU US$0.30/h x measured setup+execution, + NAT/IP ~1.5 h",
                 "posted_brl": None, "posted_note": "Cost Management had posted nothing yet (8-24 h lag) at export time"},
        "findings": [a["lesson"] for a in attempts if a["status"] == "FAIL"] + [
            "Databricks `trial` SKU refused on Free Trial (TrialSkuNotSupportedForSubscriptionType)",
            "az datafactory extension dropped the DatabricksJob activity type; pipeline published via ARM REST"],
        "replicate": "py -3.10 -m cloud360.azure_real.azure_lab preflight|provision|run|export|destroy|verify",
        "backup": {"exports": [p.name for p in exports], "export_sha256": hashlib.sha256(exports[-1].read_bytes()).hexdigest() if exports else None},
        "destroy": scrub(destroy) if destroy else None,
    }
    final = SRC / "exports" / "azure_verify_final.json"
    if record["destroy"] is not None and final.exists():
        # the first verify still saw Azure's auto-created NetworkWatcher (free); it was removed and verified again
        record["destroy"]["verify"] = json.loads(final.read_text(encoding="utf-8-sig"))
        record["destroy"]["note"] = ("first verify found 1 leftover: NetworkWatcher_eastus, auto-created by Azure with the "
                                     "workspace VNet (no charge); NetworkWatcherRG deleted, final verify: 0 resources")
    record = scrub(record)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    out = EVIDENCE / f"{record['run_id']}.json"
    out.write_text(json.dumps(record, indent=1), encoding="utf-8")
    PUBLIC.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"evidence": out.relative_to(ROOT).as_posix(), "status": record["status"], "state": args.state,
                      "attempts": [f"{a['label']}:{a['status']}" for a in attempts], "uc_tables": len(uc_tables),
                      "estimated_usd": record["cost"]["estimated_usd"]}))


if __name__ == "__main__":
    main()
