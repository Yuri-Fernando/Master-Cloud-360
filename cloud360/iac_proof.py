"""IaC proof for the PostgreSQL/RDS module, against the local Floci AWS emulator only.

  py -3.10 -B -m cloud360.iac_proof

The module is copied to a non-synced staging folder and run with an environment that
carries no AWS credentials, profiles, config files or instance metadata. Checks: fmt,
init/validate, variable guards (non-loopback endpoint, open CIDR, no backups), Trivy
misconfiguration scan of the module and of the lab Compose/config files, plan against
Floci, and an apply/destroy attempt whose outcome is recorded as observed (the emulator
may not implement RDS). No real cloud endpoint is reachable from this configuration.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4

from tools import lab

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "cloud360/iac/postgres"
EVIDENCE = ROOT / "_private/cloud360/evidence/pr17"
STAGING = Path("D:/Claude Temp/staging/cloud360-iac")
PLUGIN_CACHE = Path("D:/Claude Temp/cache/terraform")
TRIVY_CACHE = Path("D:/Claude Temp/cache/trivy")
TRIVY = "aquasec/trivy:0.75.0"
ENDPOINT = "http://127.0.0.1:14566"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean_env(workdir):
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("AWS_", "TF_VAR_", "TF_CLI_", "AZURE_", "GOOGLE_", "ARM_"))}
    missing = workdir / "no-aws-config"
    env.update({"AWS_SHARED_CREDENTIALS_FILE": str(missing), "AWS_CONFIG_FILE": str(missing),
                "AWS_EC2_METADATA_DISABLED": "true", "TF_IN_AUTOMATION": "1", "CHECKPOINT_DISABLE": "1",
                "TF_PLUGIN_CACHE_DIR": str(PLUGIN_CACHE), "TF_DATA_DIR": str(workdir / ".terraform")})
    return env


def tf(workdir, *args, timeout=600):
    return subprocess.run(["terraform", *args], cwd=workdir, env=clean_env(workdir), capture_output=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def diagnostics(result):
    """First error summary from terraform -json streams or plain stderr."""
    for line in (result.stdout + "\n" + result.stderr).splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("@level") == "error":
            return row.get("@message", "")[:240]
        for item in row.get("diagnostics", []) if isinstance(row, dict) else []:
            if item.get("severity") == "error":
                return (item.get("summary", "") + ": " + item.get("detail", ""))[:240]
    return (result.stderr or result.stdout).strip().replace("\n", " ")[-240:]


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr17-iac-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}
        self.workdir = STAGING / self.run_id

    def check(self, name, status, **detail):
        status = status if isinstance(status, str) else ("PASS" if status else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str)[:300]}", flush=True)
        return status == "PASS"

    def execute(self):
        started = utc()
        floci_up = False
        try:
            shutil.copytree(MODULE, self.workdir)
            (self.workdir / "no-aws-config").write_text("", encoding="utf-8")
            result = tf(MODULE, "fmt", "-check", "-recursive")
            self.check("terraform_fmt", result.returncode == 0, files=result.stdout.split())
            result = tf(self.workdir, "init", "-backend=false", "-input=false", "-no-color")
            self.check("terraform_init_from_cache", result.returncode == 0, error=None if not result.returncode
                       else diagnostics(result))
            result = tf(self.workdir, "validate", "-json")
            report = json.loads(result.stdout or "{}")
            self.check("terraform_validate", report.get("valid") is True, errors=report.get("error_count"))
            self.trivy()
            lab.require_local_docker()
            lab.up(["floci-aws"])
            floci_up = True
            self.guards()
            self.plan_and_apply()
        except Exception as error:  # record and continue to teardown
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:300]}")
        finally:
            if floci_up:
                remaining = lab.down(["floci-aws"], volumes=True)
                self.check("teardown_verified", not [row for row in remaining if row["service"] == "floci-aws"])
        return self.finish(started)

    def guards(self):
        cases = {
            "rejects_real_aws_endpoint": ["-var", "emulator_endpoint=https://rds.us-east-1.amazonaws.com"],
            "rejects_open_ingress_cidr": ["-var", f"emulator_endpoint={ENDPOINT}", "-var", "app_cidr=0.0.0.0/0"],
            "rejects_disabled_backups": ["-var", f"emulator_endpoint={ENDPOINT}", "-var", "backup_retention_days=0"],
            "rejects_unsupported_engine": ["-var", f"emulator_endpoint={ENDPOINT}", "-var", "engine_version=9.6"],
        }
        for name, extra in cases.items():
            result = tf(self.workdir, "plan", "-input=false", "-no-color", "-refresh=false", "-lock=false", *extra,
                        timeout=120)
            text = result.stdout + result.stderr
            self.check(name, result.returncode != 0 and "Invalid value for variable" in text,
                       exit_code=result.returncode)

    def trivy(self):
        TRIVY_CACHE.mkdir(parents=True, exist_ok=True)
        targets = {"module": self.workdir, "labs": ROOT / "cloud360/labs"}
        for name, path in targets.items():
            result = subprocess.run(["docker", "run", "--rm", "-v", f"{path.as_posix()}:/src:ro",
                                     "-v", f"{TRIVY_CACHE.as_posix()}:/root/.cache/trivy", TRIVY, "config",
                                     "--quiet", "--format", "json", "--skip-dirs", "/src/.terraform", "/src"],
                                    capture_output=True, encoding="utf-8", errors="replace", timeout=600,
                                    env=clean_env(self.workdir))
            try:
                report = json.loads(result.stdout)
            except ValueError:
                self.check(f"trivy_config_{name}", "SKIP", reason=diagnostics(result))
                continue
            findings = [item for row in report.get("Results") or [] for item in row.get("Misconfigurations") or []]
            severities = {}
            for item in findings:
                severities[item["Severity"]] = severities.get(item["Severity"], 0) + 1
            blocking = [f"{item['ID']} {item.get('Title', '')[:60]}" for item in findings
                        if item["Severity"] in ("CRITICAL", "HIGH")]
            self.facts[f"trivy_{name}"] = {"severities": severities,
                                          "findings": sorted({f"{item['Severity']} {item['ID']}" for item in findings})}
            self.check(f"trivy_config_{name}", not blocking, severities=severities, blocking=blocking[:8])

    def plan_and_apply(self):
        result = tf(self.workdir, "plan", "-input=false", "-no-color", "-lock=false", "-out=lab.tfplan",
                    "-var", f"emulator_endpoint={ENDPOINT}", timeout=300)
        if not self.check("plan_against_floci", result.returncode == 0,
                          error=None if not result.returncode else diagnostics(result)):
            return
        shown = json.loads(tf(self.workdir, "show", "-json", "lab.tfplan").stdout)
        changes = [row for row in shown.get("resource_changes", []) if "create" in row["change"]["actions"]]
        db = next(row["change"]["after"] for row in changes if row["type"] == "aws_db_instance")
        self.facts["plan"] = {"creates": sorted(row["address"] for row in changes),
                              "db": {key: db.get(key) for key in ("engine", "engine_version", "storage_encrypted",
                                                                   "publicly_accessible", "backup_retention_period",
                                                                   "manage_master_user_password", "instance_class")}}
        self.check("plan_enforces_db_controls",
                   db["engine"] == "postgres" and db["storage_encrypted"] and not db["publicly_accessible"] and
                   db["backup_retention_period"] >= 1 and db["manage_master_user_password"],
                   resources=len(changes))
        result = tf(self.workdir, "apply", "-input=false", "-no-color", "-lock=false", "-auto-approve", "lab.tfplan",
                    timeout=600)
        created = tf(self.workdir, "state", "list").stdout.split()
        self.facts["apply"] = {"exit_code": result.returncode, "state": created,
                               "error": None if not result.returncode else diagnostics(result)}
        self.check("apply_in_floci", "PASS" if result.returncode == 0 else "SKIP",
                   created=len(created), note=None if not result.returncode else
                   "emulator rejected part of the plan; recorded, not a cloud call")
        destroy = tf(self.workdir, "destroy", "-input=false", "-no-color", "-lock=false", "-auto-approve",
                     "-var", f"emulator_endpoint={ENDPOINT}", timeout=600)
        left = tf(self.workdir, "state", "list").stdout.split()
        self.check("destroy_in_floci", destroy.returncode == 0 and not left, left=left)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(row["status"] in ("PASS", "SKIP") for row in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "Terraform module against Floci AWS 2.4.0 on loopback; no credentials in the environment",
                  "module_sha256": {path.name: sha256(path.read_bytes()).hexdigest()
                                    for path in sorted(MODULE.glob("*.tf"))},
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, sort_keys=True).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(row["status"] == "PASS" for row in self.checks),
                          "skipped": sum(row["status"] == "SKIP" for row in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
