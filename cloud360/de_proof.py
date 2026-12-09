"""Azure & Databricks Engineering Lab proof: every stage end to end, at the final local scale, with evidence.

  py -3.10 -B -m cloud360.de_proof                 # full run (tens of minutes; Docker required)
  py -3.10 -B -m cloud360.de_proof --quick         # small scale, same stages (smoke)

Execution levels are recorded per stage and never promoted:
  A_LOCAL_SPARK_DELTA       real Spark 3.5.3 + Delta 3.2.1 in a container (--network none, no socket, no privilege)
  A_LOCAL_PROCESS           real code on the host (REST mock on loopback, git sandbox, credit lab)
  SEMANTIC_EQUIVALENT       local ADF runner / local Workflow runner: same JSON/YAML, local executor
  OSS_EQUIVALENT            PostgreSQL JSONB standing in for a document store (no RU reported)
  OFFLINE_SCHEMA_VALIDATION bundle checked against the Databricks CLI schema; workspace validate is BLOCKED
  MOCK_CLIENT               Unity Catalog through Argus' provider with a mock client over real local metadata
Nothing here touches Azure, Databricks, AWS or any account. Real cloud spend: R$ 0.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import traceback
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/de_lab"
PUBLIC = ROOT / "docs/labs/de_lab"
SCALES = {"full": {"months": 4, "rows_per_month": 25_000, "page_size": 1000, "filter": 1_000_000, "apis": 1_000_000,
                   "formats": 1_000_000, "recovery": 200_000, "perf": "100000,1000000,5000000", "spill": "5000000",
                   "nosql": 500_000},
          "quick": {"months": 2, "rows_per_month": 1_500, "page_size": 300, "filter": 50_000, "apis": 50_000,
                    "formats": 50_000, "recovery": 20_000, "perf": "100000", "spill": "200000", "nosql": 20_000}}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git(*args):
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else None


def scalars(obj: dict | None) -> dict:
    """Top-level numeric/boolean values only: safe to publish (no paths, no free text)."""
    return {k: v for k, v in (obj or {}).items() if isinstance(v, (bool, int, float)) and not isinstance(v, str)}


class Proof:
    def __init__(self, scale: str):
        self.scale, self.cfg = scale, SCALES[scale]
        self.run_id = f"cloud360-de-lab-{uuid4().hex[:12]}"
        self.stages: list[dict] = []

    def stage(self, name: str, level: str, fn):
        print(f"[....] {name}", flush=True)
        t0 = time.perf_counter()
        try:
            result = fn()
            ok = bool(result.get("ok", result.get("exit_code") == 0))
            status = "PASS" if ok else "FAIL"
            error = None
        except Exception as exc:  # recorded, never hidden
            result, status, error = {}, "FAIL", f"{type(exc).__name__}: {exc}"[:600]
            traceback.print_exc()
        row = {"name": name, "level": level, "status": status, "wall_s": round(time.perf_counter() - t0, 1),
               "error": error, "result": result}
        self.stages.append(row)
        print(f"[{status}] {name} {row['wall_s']}s {error or ''}", flush=True)
        return result

    def execute(self) -> dict:
        from cloud360.data_engineering import (credit_bridge, git_dr, nosql, orchestration, reconcile, runtime, sources,
                                               uc_governance, workflow_local)
        cfg = self.cfg
        started = utc()
        pre = runtime.preflight()
        if not pre["ok"]:
            raise SystemExit(f"preflight failed: {pre}")
        with runtime.lab_lock():
            work = runtime.workspace(f"proof-{self.run_id[-12:]}")
            vol = runtime.data_volume(f"proof-{self.run_id[-12:]}")
            manifest = self.stage("sources_rest_cdc_build", "A_LOCAL_PROCESS",
                                  lambda: {**sources.build(work, months=cfg["months"], rows_per_month=cfg["rows_per_month"],
                                                           page_size=cfg["page_size"]), "ok": True})
            drift = manifest.get("rest", {}).get("drift_from_page", 1)
            self.stage("adf_pipeline_S1_S4_medallion", "SEMANTIC_EQUIVALENT + A_LOCAL_SPARK_DELTA",
                       lambda: orchestration.run_scenarios(work, vol, drift))
            self.stage("gold_vs_oracle", "A_LOCAL_PROCESS", lambda: reconcile.gold_vs_oracle(work))
            self.stage("databricks_bundle_offline_validate", "OFFLINE_SCHEMA_VALIDATION", lambda: workflow_local.validate())

            def workflow():
                a = workflow_local.run_local(work, vol, {"run_date": "2025-06-30", "drift_from_page": drift})
                b = workflow_local.run_local(work, vol, {"run_date": "2025-07-01", "drift_from_page": drift},
                                             fail_task_attempts={"medallion": 2})
                checks = {"A_success": a["run_status"] == "SUCCESS",
                          "B_medallion_failed_after_retries": b["tasks"].get("medallion") == "FAILED",
                          "B_commit_skipped_upstream_failed": b["tasks"].get("commit_watermark") == "UPSTREAM_FAILED",
                          "B_failure_notification": bool(b["notifications"])}
                return {"A": a, "B": b, "checks": checks, "ok": all(checks.values())}
            self.stage("databricks_workflow_local_A_B", "SEMANTIC_EQUIVALENT + A_LOCAL_SPARK_DELTA", workflow)

            def governance():
                uc_governance.metadata_json(work)
                r = runtime.run_job(work, "catalog_export", [], cpus=2, memory="6g", volume=vol)
                g = uc_governance.govern(work, r["result"], runtime.STAGING)
                g.pop("assets", None)
                return {**g, "catalog_export_exit": r["exit_code"]}
            self.stage("unity_catalog_governance", "MOCK_CLIENT + A_LOCAL_SPARK_DELTA", governance)
            self.stage("credit_bridge_gold_to_lab", "A_LOCAL_PROCESS",
                       lambda: credit_bridge.run(work / "export" / "gold_credit_features", work / "sources" / "outcomes.csv"))

            def job(name, args, memory="9g", env=None):
                r = runtime.run_job(work, name, args, cpus=4, memory=memory, volume=vol, timeout=7200, env=env)
                res = dict(r["result"])
                res.setdefault("ok", r["exit_code"] == 0)
                res["exit_code"], res["container_wall_s"], res["isolation"] = r["exit_code"], r["container_wall_s"], r["isolation"]
                if r["exit_code"] != 0:
                    res["ok"], res["stderr_tail"] = False, r["stderr_tail"]
                return res
            self.stage("spark_filter_sql_explain", "A_LOCAL_SPARK_DELTA", lambda: job("filter_sql", ["--rows", str(cfg["filter"])]))
            self.stage("spark_pandas_pandas_on_spark_rdd", "A_LOCAL_SPARK_DELTA", lambda: job("pandas_apis", ["--rows", str(cfg["apis"])]))
            self.stage("spark_formats_benchmark", "A_LOCAL_SPARK_DELTA", lambda: job("formats", ["--rows", str(cfg["formats"])]))
            self.stage("delta_time_travel_restore_vacuum", "A_LOCAL_SPARK_DELTA", lambda: job("delta_recovery", ["--rows", str(cfg["recovery"])]))
            self.stage("structured_streaming_watermark_merge", "A_LOCAL_SPARK_DELTA", lambda: job("streaming", []))
            self.stage("spark_performance_broadcast_skew_aqe", "A_LOCAL_SPARK_DELTA", lambda: job("performance", ["--sizes", cfg["perf"]]))
            self.stage("spark_spill_1g_driver", "A_LOCAL_SPARK_DELTA",
                       lambda: job("performance", ["--sizes", cfg["spill"], "--mode", "spill"], env={"LAB_DRIVER_MEMORY": "1g"}))
            self.stage("nosql_access_patterns_two_layouts", "OSS_EQUIVALENT", lambda: nosql.run(cfg["nosql"]))
            self.stage("git_disaster_recovery", "A_LOCAL_PROCESS",
                       lambda: git_dr.run(runtime.STAGING / f"git-dr-{self.run_id[-12:]}"))
            shutil.rmtree(work, ignore_errors=True)
            removed = runtime.remove_volumes()
        failed = [s["name"] for s in self.stages if s["status"] != "PASS"]
        return {"run_id": self.run_id, "status": "PASS" if not failed else "FAIL", "scale": self.scale, "scale_config": cfg,
                "started_utc": started, "finished_utc": utc(), "source_commit": git("rev-parse", "HEAD"),
                "worktree_dirty": bool(git("status", "--porcelain")), "preflight": pre, "failed_stages": failed,
                "volumes_removed": removed, "real_cloud_spend_brl": 0,
                "network": "containers --network none; host stages offline except loopback REST mock",
                "stages": self.stages}


DENY_KEYS = {"sandbox", "stderr_tail", "managed_location", "external_location", "repo", "paths", "data", "artifact"}
LOCAL_PATH = re.compile(r"([A-Za-z]:[\\/]|/work/|/data/|file:/)\S*")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def sanitize(obj):
    """Full stage results without local paths, stderr or storage locations (the privacy scan still runs after)."""
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items() if k not in DENY_KEYS}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    if isinstance(obj, str):
        return EMAIL.sub("<email>", LOCAL_PATH.sub("<lab-path>", obj))
    return obj


def public_details(record: dict) -> dict:
    return {"run_id": record["run_id"], "scale": record["scale"], "source_commit": record["source_commit"],
            "stages": {s["name"]: {"level": s["level"], "status": s["status"], "wall_s": s["wall_s"],
                                   "result": sanitize(s["result"])} for s in record["stages"]}}


def public_summary(record: dict) -> dict:
    rows = []
    for s in record["stages"]:
        res = s["result"] or {}
        rows.append({"name": s["name"], "level": s["level"], "status": s["status"], "wall_s": s["wall_s"],
                     "checks": {k: v for k, v in (res.get("checks") or {}).items() if isinstance(v, bool)},
                     "headline": scalars(res)})
    return {"run_id": record["run_id"], "status": record["status"], "scale": record["scale"], "scale_config": record["scale_config"],
            "source_commit": record["source_commit"], "worktree_dirty": record["worktree_dirty"],
            "finished_utc": record["finished_utc"], "real_cloud_spend_brl": 0, "network": record["network"], "stages": rows}


def report(summary: dict) -> str:
    lines = ["# Azure & Databricks Engineering Lab · resultados da prova", "",
             f"Execução `{summary['run_id']}` · status **{summary['status']}** · escala `{summary['scale']}` · commit "
             f"`{(summary['source_commit'] or '')[:7]}`{' (árvore com alterações)' if summary['worktree_dirty'] else ''} · "
             f"{summary['finished_utc']}", "",
             "Gerado por `py -3.10 -B -m cloud360.de_proof`. Cada etapa declara o nível de execução: Spark/Delta reais em "
             "contêiner local; ADF e Workflows por executores locais equivalentes; Unity Catalog por cliente mock; NoSQL por "
             "equivalente OSS. **Nenhuma etapa usou Azure, Databricks ou AWS reais; gasto R$ 0.**", "",
             "| Etapa | Nível | Status | s | Checks |", "|---|---|---|---|---|"]
    for s in summary["stages"]:
        passed = sum(s["checks"].values())
        lines.append(f"| {s['name']} | {s['level']} | {s['status']} | {s['wall_s']} | {passed}/{len(s['checks'])} |")
    lines += ["", "Números completos por etapa: [DE_RESULTS.json](DE_RESULTS.json). Leitura guiada: "
              "[ESTUDO_DE_AZURE_DATABRICKS.md](ESTUDO_DE_AZURE_DATABRICKS.md).", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="small scale, same stages")
    parser.add_argument("--publish", help="regenerate the public files from an existing private evidence JSON (no run)")
    args = parser.parse_args(argv)
    from cloud360.credit_risk_proof import privacy_findings

    if args.publish:
        path = Path(args.publish)
        record = json.loads(path.read_text(encoding="utf-8"))
    else:
        record = Proof("quick" if args.quick else "full").execute()
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        path = EVIDENCE / f"{record['run_id']}.json"
        path.write_text(json.dumps(record, indent=1, default=str), encoding="utf-8")
    summary = public_summary(record)
    text = json.dumps(summary, indent=1, ensure_ascii=False)
    details = json.dumps(public_details(record), indent=1, ensure_ascii=False, default=str)
    leaks = privacy_findings(text) + privacy_findings(details)
    if leaks:
        print(f"[FAIL] privacy scan blocked public output: {leaks}")
        record["status"] = "FAIL"
    elif record["scale"] == "full":
        PUBLIC.mkdir(parents=True, exist_ok=True)
        (PUBLIC / "DE_RESULTS.json").write_text(text + "\n", encoding="utf-8")
        (PUBLIC / "DE_DETAILS.json").write_text(details + "\n", encoding="utf-8")
        (PUBLIC / "DE_REPORT.md").write_text(report(summary), encoding="utf-8")
    print(json.dumps({"run_id": record["run_id"], "status": record["status"], "failed": record["failed_stages"],
                      "evidence": str(path.resolve().relative_to(ROOT)), "sha256": sha256(path.read_bytes()).hexdigest()}))
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
