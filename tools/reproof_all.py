"""Re-run every local Cloud 360 proof, one at a time, and record the result of each (R$ 0).

  py -3.10 -B -m tools.reproof_all [--only lb_proof,tenant_proof] [--skip k8s_proof]

Only local targets run: the deploy kits keep their default (Floci, local container, local Functions host) and no
real-cloud flag is ever passed. Each proof keeps its own evidence and teardown; this runner only records exit
code, duration and the run ids printed by each proof. Evidence: _private/cloud360/evidence/reproof/<run_id>.json.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools import lab  # noqa: E402
EVIDENCE = ROOT / "_private/cloud360/evidence/reproof"
RUN_ID = re.compile(r"cloud360-[a-z0-9]+(?:-[a-z0-9]+)*-[0-9a-f]{12}")
# Order follows the dependencies between proofs (BI and FinOps read evidence written by earlier ones).
PROOFS = [
    ("themis_proof", "cloud360.themis_proof", 600),
    ("mcp_readonly_proof", "cloud360.mcp_readonly_proof", 600),
    # --bootstrap stages PostgreSQL 16 in temporary memory inside WSL when it is not installed (nothing persists)
    ("postgres_proof", "cloud360.postgres_proof --bootstrap", 900),
    ("flyway_proof", "cloud360.flyway_proof", 900),
    ("iac_proof", "cloud360.iac_proof", 900),
    ("activity_stream_proof", "cloud360.activity_stream_proof", 1500),
    ("serverless_proof", "cloud360.serverless_proof", 900),
    ("aws_data_proof", "cloud360.aws_data_proof", 900),
    ("mlops_proof", "cloud360.mlops_proof", 600),
    ("observability_proof", "cloud360.observability_proof", 1200),
    ("capacity_proof", "cloud360.capacity_proof", 1200),
    ("lb_proof", "cloud360.lb_proof", 1200),
    ("tenant_proof", "cloud360.tenant_proof", 1200),
    ("rag_proof", "cloud360.rag_proof", 900),
    ("chaos_proof", "cloud360.chaos_proof", 1200),
    ("finops_proof", "cloud360.finops_proof", 1200),
    ("bi_proof", "cloud360.bi_proof", 1200),
    # The matrix is regenerated from the module registry first: proving a matrix older than the registry made
    # its test fail after every module change (REAUDITORIA §9). The proof pins the hash the dashboard reads.
    ("market_matrix_build", "tools.market_matrix build", 300),
    ("market_matrix", "tools.market_matrix proof", 300),
    ("k8s_proof", "cloud360.k8s_proof", 1800),
    ("drift_proof", "cloud360.aiops.drift_proof", 900),
    ("aiops_evaluation", "cloud360.aiops.evaluation", 600),
    ("aiops_study", "cloud360.aiops.study --markdown docs/audit/AIOPS_STUDY.md", 1200),
    ("rag_retrieval_study", "cloud360.rag_retrieval_study", 1200),
    ("aws_deploy_floci", "cloud360.aws_deploy_proof", 1200),
    ("gcp_deploy_local", "cloud360.gcp_deploy_proof", 900),
    ("azure_deploy_local", "cloud360.azure_deploy_proof", 900),
    # Local pins of the reused repositories, then the credit risk lab that reads two of them at their pins.
    ("repo_pins", "tools.repo_pins", 300),
    ("credit_risk_proof", "cloud360.credit_risk_proof", 1200),
    ("dashboard_ui_proof", "cloud360.dashboard_ui_proof", 900),
    # Offline backup restore (needs the external backup folder of this machine) and the supply chain review.
    ("oracle_restore", "tools.oracle_restore", 1200),
    ("supply_chain", "cloud360.supply_chain --markdown docs/audit/SUPPLY_CHAIN.md", 2400),
]


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(name, module, timeout):
    started, clock = utc(), monotonic()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        result = subprocess.run([sys.executable, "-B", "-m", *module.split()], cwd=ROOT, capture_output=True, timeout=timeout,
                                env=env)
        code, out = result.returncode, (result.stdout + result.stderr).decode("utf-8", "replace")
    except subprocess.TimeoutExpired as error:
        code, out = "timeout", ((error.stdout or b"") + (error.stderr or b"")).decode("utf-8", "replace")
    ids = list(dict.fromkeys(RUN_ID.findall(out)))
    row = {"proof": name, "module": module, "started_utc": started, "seconds": round(monotonic() - clock),
           "exit": code, "status": "PASS" if code == 0 else "FAIL", "run_ids": ids[-6:]}
    if code != 0:
        row["tail"] = out[-1500:]
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", default="")
    parser.add_argument("--skip", default="")
    args = parser.parse_args(argv)
    only = {x for x in args.only.split(",") if x}
    skip = {x for x in args.skip.split(",") if x}
    record = {"run_id": f"cloud360-reproof-{uuid4().hex[:12]}", "started_utc": utc(), "real_cloud_spend_brl": 0,
              "scope": "re-execution of every local proof; no real-cloud target", "results": []}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / f"{record['run_id']}.json"
    # One runner at a time on the shared Compose project; child proofs inherit the lock (tools.lab).
    lab.acquire_lab("reproof_all")
    for name, module, timeout in PROOFS:
        if (only and name not in only) or name in skip:
            continue
        row = run(name, module, timeout)
        record["results"].append(row)
        print(f"{row['status']}  {name}  {row['seconds']}s  {row['run_ids'][-1:] or ''}", flush=True)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    results = record["results"]
    record.update(finished_utc=utc(), passed=sum(r["status"] == "PASS" for r in results), total=len(results),
                  status="PASS" if results and all(r["status"] == "PASS" for r in results) else "FAIL")
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: record[k] for k in ("run_id", "status", "passed", "total")}))
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
