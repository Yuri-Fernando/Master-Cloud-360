"""Bind the ADF pipeline JSON to the lab's real steps and run the orchestration scenarios.

Handlers (what each activity *does* locally):
- Lookup             -> control/watermark.json
- Copy (RestSource)  -> MockApi (loopback) + rest_ingest.ingest into landing/   [real HTTP, local]
- GetMetadata        -> landing directory listing
- DatabricksNotebook -> runtime.run_job(<job>) in the isolated Spark container     [real Spark/Delta, local]
- Web                -> quality checks / Gold reconciliation / watermark commit / alert (local functions)

Injected faults are explicit arguments (never random) and are labelled in the evidence.
Equivalence: the ADF *control flow* is interpreted locally (adf_runner, partial); nothing here is Azure.
"""
from __future__ import annotations

import json
from pathlib import Path

from cloud360.data_engineering import adf_runner, reconcile, rest_ingest, runtime

ADF_DIR = Path(__file__).with_name("adf")


def load_adf() -> tuple[dict, dict]:
    pipelines = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in ADF_DIR.glob("pl_*.json")}
    triggers = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in ADF_DIR.glob("tr_*.json")}
    return pipelines, triggers


class LabHandlers:
    def __init__(self, work: Path, volume: str | None, fail_notebook_attempts: int = 0, fail_copy: bool = False,
                 tamper_reconcile: bool = False, cpus: int = 4, memory: str = "8g"):
        self.work, self.volume, self.cpus, self.memory = work, volume, cpus, memory
        self.fail_notebook_left, self.fail_copy, self.tamper = fail_notebook_attempts, fail_copy, tamper_reconcile
        self.alerts: list[str] = []
        self.job_results: list[dict] = []
        self.copy_stats: list[dict] = []
        self._reconcile = None

    def mapping(self) -> dict:
        return {"Lookup": self.lookup, "Copy": self.copy, "GetMetadata": self.get_metadata,
                "DatabricksNotebook": self.notebook, "Web": self.web}

    def _control(self) -> Path:
        path = self.work / "control" / "watermark.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(json.dumps({"watermark": "1970-01-01"}))
        return path

    def lookup(self, act, tp, ctx):
        return {"firstRow": json.loads(self._control().read_text())}

    def copy(self, act, tp, ctx):
        if self.fail_copy:
            raise RuntimeError("injected: source API unreachable (non-transient)")
        pages = json.loads((self.work / "sources" / "rest_pages.json").read_text(encoding="utf-8"))
        with rest_ingest.MockApi(pages) as api:
            stats = rest_ingest.ingest(api.url, self.work / tp["sink"]["path"])
        self.copy_stats.append(stats)
        return {"rowsCopied": stats["records_landed"], "pagesWritten": stats["pages_written"],
                "pagesSkippedIdempotent": stats["pages_skipped_idempotent"], "retries": stats["retries"]}

    def get_metadata(self, act, tp, ctx):
        folder = self.work / tp["path"]
        items = sorted(p.name for p in folder.glob("page_*.json")) if folder.exists() else []
        return {"exists": folder.exists(), "childItems": [{"name": n, "type": "File"} for n in items]}

    def notebook(self, act, tp, ctx):
        if self.fail_notebook_left > 0:
            self.fail_notebook_left -= 1
            raise RuntimeError("injected: transient cluster/driver failure before the notebook started")
        job = tp["notebookPath"].rsplit("/", 1)[-1]
        args = []
        for key, value in tp.get("baseParameters", {}).items():
            args += [f"--{key}", str(value)]
        out = runtime.run_job(self.work, job, args, cpus=self.cpus, memory=self.memory, volume=self.volume)
        self.job_results.append(out)
        if out["exit_code"] != 0 or not out["result"].get("ok"):
            raise RuntimeError(f"notebook {job} failed: exit={out['exit_code']} tail={out['stderr_tail'][-2:]}")
        return {"runOutput": {"ok": True, "bronze_rows_added": out["result"]["layers"]["bronze_rows_added_this_run"]},
                "runPageUrl": "local://container"}

    def _reconciled(self):
        if self._reconcile is None:
            self._reconcile = reconcile.gold_vs_oracle(self.work)
            if self.tamper:
                self._reconcile = dict(self._reconcile, ok=False, tampered="injected for the drill")
        return self._reconcile

    def web(self, act, tp, ctx):
        url = tp["url"]
        if url.startswith("local://quality/"):
            r, check = self._reconciled(), url.rsplit("/", 1)[-1]
            passed = {"features_match_oracle": all(f["rows_over_tolerance"] == 0 for f in r["features"].values()),
                      "no_missing_labels": r["label_mismatches"] == 0,
                      "no_unexpected_rows": r["unexpected_in_gold"] == 0 and r["missing_in_gold"] == 0}[check]
            if not passed:
                raise RuntimeError(f"quality check {check} failed")
            return {"check": check, "passed": True}
        if url == "local://reconcile/gold":
            return {"ok": bool(self._reconciled()["ok"])}
        if url == "local://control/watermark":
            self._control().write_text(json.dumps({"watermark": tp["watermark"]}))
            return {"committed": tp["watermark"]}
        if url == "local://alert":
            self.alerts.append(tp["message"])
            return {"sent": True, "channel": "local log (no external notification)"}
        raise RuntimeError(f"unknown local url {url}")


def run_scenarios(work: Path, volume: str, drift_from_page: int) -> dict:
    pipelines, triggers = load_adf()
    out = {"trigger_next_fires": adf_runner.schedule_fire_times(
        triggers["tr_daily_0200_brt"], adf_runner.datetime(2025, 6, 29, 12, 0, tzinfo=adf_runner.timezone.utc), 3), "scenarios": {}}

    def scenario(name, run_date, **faults):
        handlers = LabHandlers(work, volume, **faults)
        runner = adf_runner.Runner(pipelines, handlers.mapping(), sleep=lambda s: None)
        result = runner.run("pl_credit_lakehouse", {"run_date": run_date, "drift_from_page": drift_from_page})
        out["scenarios"][name] = {
            "faults": faults, "status": result["status"], "activities": result["activities"],
            "attempts": [{k: e.get(k) for k in ("pipeline", "activity", "status", "attempt", "error")} for e in runner.log],
            "watermark_after": json.loads((work / "control" / "watermark.json").read_text())["watermark"],
            "alerts": handlers.alerts, "copy": handlers.copy_stats,
            "bronze_rows_added": [j["result"]["layers"]["bronze_rows_added_this_run"] for j in handlers.job_results if j["result"]],
            "container_runs": len(handlers.job_results)}

    scenario("S1_happy_path_with_transient_notebook_failure", "2025-06-30", fail_notebook_attempts=1)
    scenario("S2_rerun_same_date_idempotent", "2025-06-30")
    scenario("S3_permanent_copy_failure", "2025-07-01", fail_copy=True)
    scenario("S4_reconcile_failure_blocks_watermark", "2025-07-02", tamper_reconcile=True)
    s = out["scenarios"]
    out["checks"] = {
        "S1_succeeded_after_retry": s["S1_happy_path_with_transient_notebook_failure"]["status"] == "Succeeded"
        and any(a["activity"] == "RunMedallion" and a["status"] == "Failed" and a["attempt"] == 1 for a in s["S1_happy_path_with_transient_notebook_failure"]["attempts"]),
        "S1_watermark_committed": s["S1_happy_path_with_transient_notebook_failure"]["watermark_after"] == "2025-06-30",
        "S2_no_new_landing_pages": s["S2_rerun_same_date_idempotent"]["copy"][0]["pages_written"] == 0,
        "S2_no_new_bronze_rows": all(v == 0 for v in s["S2_rerun_same_date_idempotent"]["bronze_rows_added"][0].values()),
        "S3_failed_and_alerted": s["S3_permanent_copy_failure"]["status"] == "Failed" and len(s["S3_permanent_copy_failure"]["alerts"]) == 1,
        "S3_watermark_unchanged": s["S3_permanent_copy_failure"]["watermark_after"] == "2025-06-30",
        "S4_failed_and_alerted": s["S4_reconcile_failure_blocks_watermark"]["status"] == "Failed"
        and len(s["S4_reconcile_failure_blocks_watermark"]["alerts"]) == 1,
        "S4_watermark_unchanged": s["S4_reconcile_failure_blocks_watermark"]["watermark_after"] == "2025-06-30",
        "trigger_0200_brt_is_0500_utc": out["trigger_next_fires"][0]["utc"].endswith("05:00:00+00:00")}
    out["ok"] = all(out["checks"].values())
    return out
