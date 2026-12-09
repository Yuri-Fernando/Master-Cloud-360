"""Replicable REAL Azure session for the Azure & Databricks Engineering Lab (ADF + Azure Databricks + Unity Catalog).

    py -3.10 -m cloud360.azure_real.azure_lab preflight            # read-only: offer, spending limit, quota, SKUs
    py -3.10 -m cloud360.azure_real.azure_lab provision            # RG, budget, ADLS, ADF, workspace, MI role, job, pipeline
    py -3.10 -m cloud360.azure_real.azure_lab run [--rows N]       # direct job run + ADF-triggered run, evidence JSON
    py -3.10 -m cloud360.azure_real.azure_lab export               # snapshot of everything that exists only in the cloud
    py -3.10 -m cloud360.azure_real.azure_lab destroy --yes        # ordered teardown, then verify
    py -3.10 -m cloud360.azure_real.azure_lab verify               # nothing of the lab left in the subscription

Needs: Azure CLI logged in (`az login`) and, once after `provision`, one browser login to the workspace URL (a new
workspace only initialises on the first admin sign-in). Every command refuses to run unless the subscription is a
credit offer with spendingLimit=On, unless --allow-paid is given explicitly: the lab must never bill a card.
Evidence goes to _private/cloud360/azure/ (gitignored). Subscription/tenant ids and emails are never written to Git.

Lessons from the first real session (2026-12-09), encoded here:
  * Databricks `trial` SKU is refused on Free Trial/Students -> `premium` (required by Unity Catalog anyway).
  * The v5 VM series is NotAvailableForSubscription on Free Trial in eastus -> Standard_D4ds_v4 (4 vCPU = whole quota).
  * DBR 18 auto compaction raced the lab's sequential DML -> table property off + bounded idempotent retry (notebook).
  * `az datafactory pipeline create` drops the `DatabricksJob` activity type -> pipeline is PUT through ARM REST.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import random
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EVIDENCE = ROOT / "_private/cloud360/azure"
STATE = EVIDENCE / "lab_state.json"
RG, LOCATION, NODE = "rg-cloud360-de-lab", "eastus", "Standard_D4ds_v4"
WORKSPACE, JOB_NAME, PIPELINE, LINKED = "dbw-c360-delab", "c360-de-lab-medallion", "pl_c360_medallion", "ls_databricks_msi"
NOTEBOOK_PATH = "/Shared/cloud360_de_lab/c360_medallion_uc"
BUDGET, BUDGET_AMOUNT = "budget-cloud360-de-lab", 90  # billing currency (BRL on this offer) ~ the approved US$15 cap
DATABRICKS_APP = "2ff814a6-3304-4ab8-85cb-cd0e6f879c1d"  # Azure Databricks first-party application id
PROVIDERS = ["Microsoft.Databricks", "Microsoft.DataFactory", "Microsoft.Compute", "Microsoft.Network", "Microsoft.KeyVault",
             "Microsoft.ManagedIdentity", "Microsoft.Insights", "Microsoft.OperationalInsights", "Microsoft.Consumption",
             "Microsoft.CostManagement"]
ARM = "https://management.azure.com"


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def az(*args, check=True, timeout=900):
    cmd = ["az.cmd" if sys.platform == "win32" else "az", *args, "-o", "json", "--only-show-errors"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"az {' '.join(args[:3])} failed: {r.stderr.strip()[:600]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def arm(method: str, path: str, body=None, api="2018-06-01"):
    tmp = None
    args = ["rest", "--method", method, "--url", f"{ARM}{path}{'&' if '?' in path else '?'}api-version={api}"]
    if body is not None:
        tmp = EVIDENCE / ".arm_body.json"
        tmp.write_text(json.dumps(body), encoding="utf-8")
        args += ["--body", f"@{tmp}"]
    try:
        return az(*args)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def subscription() -> dict:
    return az("account", "show")


def state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def save_state(data: dict) -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(data, indent=1), encoding="utf-8")


def guard(allow_paid: bool) -> dict:
    """Refuse to touch a subscription that could bill a card."""
    sub = subscription()
    detail = arm("GET", f"/subscriptions/{sub['id']}", api="2022-12-01")
    policies = detail.get("subscriptionPolicies", {})
    offer, limit = policies.get("quotaId", "?"), policies.get("spendingLimit", "?")
    safe = limit == "On"
    if not safe and not allow_paid:
        raise SystemExit(f"REFUSED: offer={offer} spendingLimit={limit}. This lab only runs on a credit offer with a "
                         "spending limit (pass --allow-paid only with an explicitly approved budget).")
    return {"offer": offer, "spending_limit": limit, "sub": sub["id"]}


# ------------------------------------------------------------------ Databricks REST with an AAD token from az
class Workspace:
    def __init__(self, host: str):
        self.host = host
        self.tok = az("account", "get-access-token", "--resource", DATABRICKS_APP)["accessToken"]

    def call(self, method, path, body=None):
        req = urllib.request.Request(f"https://{self.host}{path}", data=json.dumps(body).encode() if body is not None else None,
                                     method=method, headers={"Authorization": f"Bearer {self.tok}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            return e.code, {"error": e.read().decode(errors="replace")[:800]}

    def wait_ready(self, minutes=20):
        for _ in range(minutes * 2):
            if self.call("GET", "/api/2.0/preview/scim/v2/Me")[0] == 200:
                return True
            time.sleep(30)
        return False

    def lts(self) -> str:
        _, v = self.call("GET", "/api/2.0/clusters/spark-versions")
        return sorted((x for x in v["versions"] if "LTS" in x["name"] and "ML" not in x["name"] and "Photon" not in x["name"]
                       and "aarch64" not in x["key"]), key=lambda x: x["key"], reverse=True)[0]["key"]


def fill(template: Path, **values) -> dict:
    text = template.read_text(encoding="utf-8")
    for k, v in values.items():
        text = text.replace("${" + k + "}", str(v))
    return json.loads(text)


# ------------------------------------------------------------------ commands
def preflight(args):
    g = guard(args.allow_paid)
    usage = {u["name"]["value"]: (int(u["currentValue"]), int(u["limit"])) for u in az("vm", "list-usage", "-l", LOCATION)}
    sku = [s for s in az("vm", "list-skus", "-l", LOCATION, "--resource-type", "virtualMachines", "--size", NODE) if s["name"] == NODE]
    out = {"taken_utc": utc(), "offer": g["offer"], "spending_limit": g["spending_limit"], "regional_cores": usage.get("cores"),
           "node": NODE, "node_restrictions": [r.get("reasonCode") for r in (sku[0].get("restrictions", []) if sku else [])],
           "node_family_quota": usage.get(sku[0]["family"]) if sku else None}
    print(json.dumps(out, indent=1))
    return out


def provision(args):
    g = guard(args.allow_paid)
    st = state()
    st["network_watcher_created_by_lab"] = "NetworkWatcherRG" not in [x["name"] for x in az("group", "list")]
    for p in PROVIDERS:
        az("provider", "register", "--namespace", p)
    expires = (datetime.now(timezone.utc) + timedelta(hours=72)).strftime("%Y-%m-%dT%H:%MZ")
    az("group", "create", "-n", RG, "-l", LOCATION, "--tags", "project=cloud360-de-lab", f"expires={expires}")
    arm("PUT", f"/subscriptions/{g['sub']}/providers/Microsoft.Consumption/budgets/{BUDGET}", {"properties": {
        "category": "Cost", "amount": BUDGET_AMOUNT, "timeGrain": "Monthly",
        "timePeriod": {"startDate": datetime.now(timezone.utc).strftime("%Y-%m-01T00:00:00Z"),
                       "endDate": (datetime.now(timezone.utc) + timedelta(days=80)).strftime("%Y-%m-01T00:00:00Z")},
        "filter": {"dimensions": {"name": "ResourceGroupName", "operator": "In", "values": [RG]}},
        "notifications": {n: {"enabled": True, "operator": "GreaterThan", "threshold": th, "contactRoles": ["Owner"],
                              "thresholdType": kind} for n, th, kind in (("a50", 50, "Actual"), ("a90", 90, "Actual"), ("f100", 100, "Forecasted"))}}},
        api="2023-05-01")
    sfx = st.get("suffix") or "".join(random.choices(string.ascii_lowercase, k=5))
    storage, factory = f"stc360delab{sfx}", f"adf-c360-delab-{sfx}"
    az("storage", "account", "create", "-n", storage, "-g", RG, "-l", LOCATION, "--sku", "Standard_LRS", "--kind", "StorageV2",
       "--hns", "true", "--min-tls-version", "TLS1_2", "--allow-blob-public-access", "false", "--tags", "project=cloud360-de-lab")
    az("extension", "add", "-n", "datafactory", check=False)
    az("extension", "add", "-n", "databricks", check=False)
    az("datafactory", "create", "-n", factory, "-g", RG, "-l", LOCATION, "--tags", "project=cloud360-de-lab")
    ws = az("databricks", "workspace", "create", "-n", WORKSPACE, "-g", RG, "-l", LOCATION, "--sku", "premium",
            "--tags", "project=cloud360-de-lab", timeout=1800)
    st.update({"suffix": sfx, "storage": storage, "factory": factory, "workspace_host": ws["workspaceUrl"],
               "managed_rg": ws["managedResourceGroupId"].rsplit("/", 1)[-1], "provisioned_utc": utc()})
    save_state(st)
    mi = az("datafactory", "show", "-n", factory, "-g", RG)["identity"]["principalId"]
    az("role", "assignment", "create", "--assignee-object-id", mi, "--assignee-principal-type", "ServicePrincipal",
       "--role", "Contributor", "--scope", ws["id"])
    print(f"Open https://{ws['workspaceUrl']} once in a browser (first admin sign-in initialises the workspace)...")
    w = Workspace(ws["workspaceUrl"])
    if not w.wait_ready():
        raise SystemExit("workspace not initialised: sign in once at the URL above, then rerun `provision`")
    _, me = w.call("GET", "/api/2.0/preview/scim/v2/Me")
    w.call("POST", "/api/2.0/workspace/mkdirs", {"path": NOTEBOOK_PATH.rsplit("/", 1)[0]})
    src = (HERE / "databricks/c360_medallion_uc.py").read_bytes()
    w.call("POST", "/api/2.0/workspace/import", {"path": NOTEBOOK_PATH, "format": "SOURCE", "language": "PYTHON", "overwrite": True,
                                                  "content": base64.b64encode(src).decode()})
    job = fill(HERE / "databricks/job_c360_medallion.json", SPARK_VERSION=w.lts(), NODE_TYPE=NODE, USER_NAME=me["userName"],
               NOTEBOOK_PATH=NOTEBOOK_PATH)
    _, found = w.call("GET", f"/api/2.1/jobs/list?name={JOB_NAME}")
    if found.get("jobs"):
        job_id = found["jobs"][0]["job_id"]
        w.call("POST", "/api/2.1/jobs/reset", {"job_id": job_id, "new_settings": job})
    else:
        job_id = w.call("POST", "/api/2.1/jobs/create", job)[1]["job_id"]
    base = f"/subscriptions/{g['sub']}/resourceGroups/{RG}/providers/Microsoft.DataFactory/factories/{factory}"
    arm("PUT", f"{base}/linkedservices/{LINKED}", fill(HERE / "adf/ls_databricks_msi.json", WORKSPACE_HOST=ws["workspaceUrl"], WORKSPACE_ID=ws["id"]))
    arm("PUT", f"{base}/pipelines/{PIPELINE}", fill(HERE / "adf/pl_c360_medallion.json", JOB_ID=job_id))
    st.update({"job_id": job_id, "notebook_sha256": hashlib.sha256(src).hexdigest()})
    save_state(st)
    print(json.dumps({k: st[k] for k in ("storage", "factory", "workspace_host", "job_id")}, indent=1))


def run(args):
    guard(args.allow_paid)
    st = state()
    w = Workspace(st["workspace_host"])
    sub = subscription()["id"]
    record = {"started_utc": utc(), "rows": args.rows, "runs": []}
    # 1) direct job run (Databricks Jobs API)
    rid = w.call("POST", "/api/2.1/jobs/run-now", {"job_id": st["job_id"], "job_parameters": {"rows": str(args.rows)}})[1]["run_id"]
    record["runs"].append(_wait_job(w, rid, "databricks_jobs_api"))
    # 2) ADF pipeline that triggers the same job through managed identity
    base = f"/subscriptions/{sub}/resourceGroups/{RG}/providers/Microsoft.DataFactory/factories/{st['factory']}"
    adf_run = arm("POST", f"{base}/pipelines/{PIPELINE}/createRun", {"rows": str(args.rows)})["runId"]
    while True:
        time.sleep(30)
        pr = arm("GET", f"{base}/pipelineruns/{adf_run}")
        if pr["status"] in ("Succeeded", "Failed", "Cancelled"):
            break
    acts = arm("POST", f"{base}/pipelineruns/{adf_run}/queryActivityruns",
               {"lastUpdatedAfter": pr["runStart"], "lastUpdatedBefore": "2099-01-01T00:00:00Z"})
    _, jobs = w.call("GET", f"/api/2.1/jobs/runs/list?job_id={st['job_id']}&limit=1")
    record["adf"] = {"pipeline_run_id": adf_run, "status": pr["status"], "duration_ms": pr.get("durationInMs"),
                     "activities": [{"name": a["activityName"], "type": a["activityType"], "status": a["status"],
                                     "duration_ms": a.get("durationInMs"), "error": (a.get("error") or {}).get("message")}
                                    for a in acts.get("value", [])]}
    record["runs"].append(_wait_job(w, jobs["runs"][0]["run_id"], "adf_triggered"))
    record["finished_utc"] = utc()
    record["status"] = "PASS" if record["adf"]["status"] == "Succeeded" and all(r["ok"] for r in record["runs"]) else "FAIL"
    out = EVIDENCE / "runs" / f"azure_real_run_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"status": record["status"], "evidence": str(out.relative_to(ROOT))}))


def _wait_job(w: Workspace, run_id: int, how: str) -> dict:
    while True:
        _, run_ = w.call("GET", f"/api/2.1/jobs/runs/get?run_id={run_id}")
        if run_["state"]["life_cycle_state"] in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
            break
        time.sleep(30)
    task = run_["tasks"][0]
    _, out = w.call("GET", f"/api/2.1/jobs/runs/get-output?run_id={task['run_id']}")
    res = json.loads(out["notebook_output"]["result"]) if out.get("notebook_output", {}).get("result") else None
    return {"how": how, "job_run_id": run_id, "state": run_["state"], "setup_ms": run_.get("setup_duration"),
            "execution_ms": run_.get("execution_duration"), "ok": bool(res and res.get("ok")), "result": res,
            "error": out.get("error")}


def export(args):
    """Everything that would be lost at teardown: definitions, run history, UC metadata, inventory, cost."""
    st = state()
    sub = subscription()["id"]
    snap = {"taken_utc": utc(), "state": {k: v for k, v in st.items()}}
    snap["resources"] = [{"type": r["type"], "name": r["name"], "rg": r["resourceGroup"]} for r in az("resource", "list", "-g", RG)]
    if st.get("managed_rg"):
        snap["managed_resources"] = [{"type": r["type"], "name": r["name"]} for r in az("resource", "list", "-g", st["managed_rg"], check=False) or []]
    base = f"/subscriptions/{sub}/resourceGroups/{RG}/providers/Microsoft.DataFactory/factories/{st.get('factory')}"
    snap["adf"] = {"pipeline": arm("GET", f"{base}/pipelines/{PIPELINE}"), "linked_service": arm("GET", f"{base}/linkedservices/{LINKED}"),
                   "runs": arm("POST", f"{base}/queryPipelineRuns", {"lastUpdatedAfter": "2026-01-01T00:00:00Z",
                                                                      "lastUpdatedBefore": "2099-01-01T00:00:00Z"}).get("value", [])}
    ws_id = az("databricks", "workspace", "show", "-n", WORKSPACE, "-g", RG)["id"]
    snap["role_assignments"] = [{"role": r["roleDefinitionName"], "type": r["principalType"]}
                                for r in az("role", "assignment", "list", "--scope", ws_id)]
    w = Workspace(st["workspace_host"])
    snap["databricks"] = {"job": w.call("GET", f"/api/2.1/jobs/get?job_id={st['job_id']}")[1],
                          "runs": w.call("GET", "/api/2.1/jobs/runs/list?limit=25&expand_tasks=true")[1].get("runs", []),
                          "metastore": w.call("GET", "/api/2.1/unity-catalog/metastore_summary")[1],
                          "catalogs": [c["name"] for c in w.call("GET", "/api/2.1/unity-catalog/catalogs")[1].get("catalogs", [])]}
    cat = "dbw_c360_delab"
    tables = []
    for schema in ("c360_bronze", "c360_silver", "c360_gold"):
        for t in w.call("GET", f"/api/2.1/unity-catalog/tables?catalog_name={cat}&schema_name={schema}")[1].get("tables", []):
            full = f"{cat}.{schema}.{t['name']}"
            tables.append({"name": full, "type": t.get("table_type"), "format": t.get("data_source_format"),
                           "owner": "<owner>", "properties": {k: v for k, v in (t.get("properties") or {}).items() if k.startswith("delta.")},
                           "grants": w.call("GET", f"/api/2.1/unity-catalog/permissions/table/{full}")[1].get("privilege_assignments", [])})
    snap["databricks"]["uc_tables"] = tables
    query = {"type": "ActualCost", "timeframe": "MonthToDate",
             "dataset": {"granularity": "None", "aggregation": {"c": {"name": "Cost", "function": "Sum"}},
                         "grouping": [{"type": "Dimension", "name": "ServiceName"}]}}
    for attempt in range(4):  # Cost Management throttles hard (429); the rest of the export must not be lost
        try:
            snap["cost"] = arm("POST", f"/subscriptions/{sub}/providers/Microsoft.CostManagement/query", query, api="2023-11-01")
            break
        except RuntimeError as exc:
            snap["cost"] = {"error": str(exc)[-200:]}
            time.sleep(20 * (attempt + 1))
    out = EVIDENCE / "exports" / f"azure_export_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(snap, indent=1, default=str).replace(sub, "<subscription>")
    out.write_text(raw, encoding="utf-8")
    print(json.dumps({"export": str(out.relative_to(ROOT)), "sha256": hashlib.sha256(raw.encode()).hexdigest(),
                      "resources": len(snap["resources"]), "uc_tables": len(tables), "adf_runs": len(snap["adf"]["runs"]),
                      "job_runs": len(snap["databricks"]["runs"])}))


def destroy(args):
    if not args.yes:
        raise SystemExit("refusing without --yes (irreversible; run `export` first)")
    st = state()
    sub = subscription()["id"]
    log = {"started_utc": utc(), "steps": []}
    step = lambda name, fn: log["steps"].append({"step": name, "utc": utc(), **_try(fn)})
    if st.get("workspace_host") and st.get("job_id"):
        w = Workspace(st["workspace_host"])
        step("cancel_active_runs", lambda: w.call("POST", "/api/2.1/jobs/runs/cancel-all", {"job_id": st["job_id"]}))
    step("delete_databricks_workspace", lambda: az("databricks", "workspace", "delete", "-n", WORKSPACE, "-g", RG, "-y", timeout=3600))
    step("delete_resource_group", lambda: az("group", "delete", "-n", RG, "-y", timeout=3600))
    step("delete_budget", lambda: arm("DELETE", f"/subscriptions/{sub}/providers/Microsoft.Consumption/budgets/{BUDGET}", api="2023-05-01"))
    # Azure auto-creates NetworkWatcher_<region> in NetworkWatcherRG with the first VNet (the workspace's). Free, but
    # it was not there before the lab: remove it only if the lab created it (recorded in state at provision time).
    if st.get("network_watcher_created_by_lab", True):
        step("delete_auto_network_watcher", lambda: az("group", "delete", "-n", "NetworkWatcherRG", "-y", check=False, timeout=1800))
    log["verify"] = verify(args, quiet=True)
    log["finished_utc"] = utc()
    out = EVIDENCE / "exports" / f"azure_destroy_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(log, indent=1, default=str).replace(sub, "<subscription>"), encoding="utf-8")
    st["destroyed_utc"] = log["finished_utc"]
    save_state(st)
    print(json.dumps({"destroy_log": str(out.relative_to(ROOT)), "verify": log["verify"]}, indent=1))


def _try(fn):
    try:
        fn()
        return {"ok": True}
    except Exception as exc:  # recorded, never hidden
        return {"ok": False, "error": str(exc)[:400]}


def verify(args, quiet=False):
    rgs = [g["name"] for g in az("group", "list")]
    sub = subscription()["id"]
    budgets = arm("GET", f"/subscriptions/{sub}/providers/Microsoft.Consumption/budgets", api="2023-05-01").get("value", [])
    out = {"utc": utc(), "lab_rg_present": RG in rgs, "managed_rg_present": any(g.startswith("databricks-rg-dbw-c360") for g in rgs),
           "lab_budget_present": any(b["name"] == BUDGET for b in budgets), "subscription_resources": len(az("resource", "list"))}
    out["clean"] = not (out["lab_rg_present"] or out["managed_rg_present"] or out["lab_budget_present"])
    if not quiet:
        print(json.dumps(out, indent=1))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["preflight", "provision", "run", "export", "destroy", "verify"])
    p.add_argument("--rows", type=int, default=200_000)
    p.add_argument("--yes", action="store_true")
    p.add_argument("--allow-paid", action="store_true")
    a = p.parse_args(argv)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    {"preflight": preflight, "provision": provision, "run": run, "export": export, "destroy": destroy, "verify": verify}[a.command](a)


if __name__ == "__main__":
    main()
