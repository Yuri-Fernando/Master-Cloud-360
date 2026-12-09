"""Databricks Asset Bundle: offline validation + local execution of the Workflow DAG (equivalence: PARTIAL).

1. ``resolve()``  loads databricks.yml + includes and substitutes ``${var.*}`` / ``${bundle.*}`` defaults.
2. ``validate()`` checks the resolved bundle against the JSON Schema exported by the installed Databricks CLI
   (``databricks bundle schema``: a local command, no workspace, no network) plus semantic guards
   (no host/token in files, schedule PAUSED, timeouts everywhere, single-node, referenced files exist).
   ``databricks bundle validate`` itself needs workspace authentication: BLOCKED_BY_CONFIGURATION here.
3. ``run_local()`` runs the job's tasks in dependency order with ``max_retries`` and ``run_if`` semantics,
   executing each ``spark_python_task`` in the isolated Spark container (runtime.run_job).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

import yaml

from cloud360.data_engineering import runtime

BUNDLE = Path(__file__).with_name("bundle")
CLI = Path(os.environ.get("USERPROFILE", "")) / ".vscode/extensions/databricks.databricks-2.22.0-win32-x64/bin/databricks.exe"


def resolve(target: str = "dev") -> dict:
    root = yaml.safe_load((BUNDLE / "databricks.yml").read_text(encoding="utf-8"))
    for pattern in root.get("include", []):
        for path in sorted(BUNDLE.glob(pattern)):
            extra = yaml.safe_load(path.read_text(encoding="utf-8"))
            for key, value in extra.items():
                if isinstance(value, dict):
                    root.setdefault(key, {})
                    for sub, item in value.items():
                        root[key].setdefault(sub, {}).update(item) if isinstance(item, dict) else root[key].__setitem__(sub, item)
    variables = {k: v.get("default") for k, v in root.get("variables", {}).items()}
    raw = json.dumps(root)
    raw = re.sub(r"\$\{var\.([A-Za-z0-9_]+)\}", lambda m: str(variables[m.group(1)]), raw)
    raw = raw.replace("${bundle.target}", target).replace("${bundle.name}", root["bundle"]["name"])
    return json.loads(raw)


def cli_schema() -> dict | None:
    if not CLI.exists():
        return None
    out = subprocess.run([str(CLI), "bundle", "schema"], capture_output=True, text=True, encoding="utf-8", timeout=120)
    return json.loads(out.stdout) if out.returncode == 0 else None


def _drop_go_only_patterns(node) -> int:
    """Translate Go/RE2 Unicode classes (\\p{L}, \\p{N}) that Python ``re`` cannot compile; return how many.

    Deleting them would break the schema's oneOf(literal | ${interpolation}) branches, so they are translated
    to ASCII + Latin-1 ranges (an approximation, recorded in the report)."""
    count = 0
    if isinstance(node, dict):
        pattern = node.get("pattern")
        if isinstance(pattern, str) and "\\p" in pattern:
            node["pattern"] = pattern.replace("\\p{L}", "a-zA-ZÀ-ÿ").replace("\\p{N}", "0-9")
            count += 1
        for value in node.values():
            count += _drop_go_only_patterns(value)
    elif isinstance(node, list):
        for value in node:
            count += _drop_go_only_patterns(value)
    return count


def validate(target: str = "dev") -> dict:
    import jsonschema

    bundle = resolve(target)
    report = {"cli": str(CLI.name) if CLI.exists() else None, "schema_validation": "SKIPPED (CLI absent)", "errors": [],
              "bundle_validate_with_workspace": "BLOCKED_BY_CONFIGURATION (needs workspace auth; not configured/authorised)"}
    schema = cli_schema()
    if schema:
        dropped = _drop_go_only_patterns(schema)
        report["schema_patterns_translated_go_unicode_classes"] = dropped  # \p{..} is Go/RE2 syntax, not Python re
        validator = jsonschema.Draft7Validator(schema)
        errors = sorted(validator.iter_errors(bundle), key=lambda e: list(e.path))
        report["schema_validation"] = "PASS" if not errors else "FAIL"
        report["errors"] = [f"{'/'.join(map(str, e.path))}: {e.message[:160]}" for e in errors[:20]]
    text = "".join(p.read_text(encoding="utf-8") for p in BUNDLE.rglob("*.yml"))
    job = bundle["resources"]["jobs"]["credit_lakehouse"]
    files = [t["spark_python_task"]["python_file"] for t in job["tasks"] if "spark_python_task" in t]
    report["semantic"] = {
        "no_host_or_token_in_files": not re.search(r"^\s*(host|token)\s*:", text, re.M) and "dapi" not in text,
        "schedule_paused": job["schedule"]["pause_status"] == "PAUSED",
        "timezone": job["schedule"]["timezone_id"],
        "max_concurrent_runs_1": job["max_concurrent_runs"] == 1,
        "every_task_has_timeout": all("timeout_seconds" in t for t in job["tasks"]),
        "single_node_cluster": all(c["new_cluster"]["num_workers"] == 0 for c in job["job_clusters"]),
        "referenced_files_exist": {f: (BUNDLE / f).resolve().exists() for f in files}}
    sem = report["semantic"]
    report["ok"] = report["schema_validation"] in ("PASS",) and all(v for k, v in sem.items() if k not in ("timezone", "referenced_files_exist")) \
        and all(sem["referenced_files_exist"].values())
    return report


def _order(tasks: list[dict]) -> list[dict]:
    done, ordered, pending = set(), [], list(tasks)
    while pending:
        ready = [t for t in pending if all(d["task_key"] in done for d in t.get("depends_on", []))]
        if not ready:
            raise RuntimeError("dependency cycle in workflow tasks")
        for t in ready:
            ordered.append(t); done.add(t["task_key"]); pending.remove(t)
    return ordered


def _run_if(rule: str, upstream: list[str]) -> bool:
    if not upstream:
        return True
    failed = [s for s in upstream if s in ("FAILED", "UPSTREAM_FAILED")]
    return {"ALL_SUCCESS": all(s == "SUCCESS" for s in upstream), "AT_LEAST_ONE_FAILED": bool(failed),
            "ALL_DONE": True, "NONE_FAILED": not failed, "ALL_FAILED": len(failed) == len(upstream),
            "AT_LEAST_ONE_SUCCESS": "SUCCESS" in upstream}[rule]


def run_local(work: Path, volume: str, params: dict, fail_task_attempts: dict | None = None, target: str = "dev") -> dict:
    job = resolve(target)["resources"]["jobs"]["credit_lakehouse"]
    params = {**{p["name"]: p["default"] for p in job.get("parameters", [])}, **params}
    fail_left = dict(fail_task_attempts or {})
    state, attempts = {}, []
    for task in _order(job["tasks"]):
        upstream = [state[d["task_key"]] for d in task.get("depends_on", [])]
        rule = task.get("run_if", "ALL_SUCCESS")
        if not _run_if(rule, upstream):
            state[task["task_key"]] = "UPSTREAM_FAILED" if rule == "ALL_SUCCESS" else "EXCLUDED"
            continue
        spt = task["spark_python_task"]
        job_name = Path(spt["python_file"]).stem
        args = [re.sub(r"\{\{job\.parameters\.([a-z_]+)\}\}", lambda m: str(params[m.group(1)]), a) for a in spt.get("parameters", [])]
        status = "FAILED"
        for attempt in range(int(task.get("max_retries", 0)) + 1):
            if fail_left.get(task["task_key"], 0) > 0:
                fail_left[task["task_key"]] -= 1
                attempts.append({"task": task["task_key"], "attempt": attempt + 1, "status": "FAILED", "why": "injected before start"})
                continue
            out = runtime.run_job(work, job_name, args, cpus=4, memory="8g", volume=volume, timeout=int(task["timeout_seconds"]))
            ok = out["exit_code"] == 0 and out["result"].get("ok", False)
            attempts.append({"task": task["task_key"], "attempt": attempt + 1, "status": "SUCCESS" if ok else "FAILED",
                             "exit_code": out["exit_code"], "wall_s": out["container_wall_s"]})
            if ok:
                status = "SUCCESS"
                break
        state[task["task_key"]] = status
    run_status = "SUCCESS" if all(s == "SUCCESS" for s in state.values()) else "FAILED"
    return {"params": params, "tasks": state, "attempts": attempts, "run_status": run_status,
            "notifications": job.get("email_notifications", {}).get("on_failure", []) if run_status == "FAILED" else []}
