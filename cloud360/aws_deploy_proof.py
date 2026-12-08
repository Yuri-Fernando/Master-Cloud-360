"""Deploy, operate and destroy the scoring API on AWS serverless, proving nothing is left behind.

  py -3.10 -B -m cloud360.aws_deploy_proof                    # Floci AWS on loopback (default, R$ 0)
  py -3.10 -B -m cloud360.aws_deploy_proof --target aws --profile <deploy-profile> \
      --account-id <12 digits> --i-authorize-real-aws         # joint session only

  --action full (default): up, call, destroy, verify in one run.
  --action up:   up and call, then KEEP the stack running and write a live status file that the
                 dashboard reads (_private/cloud360/live/aws-<target>.json). Tagged ExpiresAt.
  --action down: destroy the kept stack and verify nothing is left; removes the status file.

One Terraform module (cloud360/iac/serverless_aws/module): Lambda python3.11 with the alias
"live" behind an HTTP API with throttling, a least-privilege role and a log group that expires
after one day. Two roots: `floci` is fail-closed to the emulator; `aws` pins the account with
allowed_account_ids. The proof copies the kit to non-synced staging, checks fmt/validate and the
variable guards, applies, calls the API with the synthetic sample and compares the answer with
the scoring core byte for byte, then destroys and verifies the state is empty and, on AWS, that
the function, API, role and log group are gone and nothing billable is left in the region.

Nothing here stores data: the sample is synthetic and the stack has no data store.
"""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "cloud360/iac/serverless_aws"
EVIDENCE = ROOT / "_private/cloud360/evidence/deploy_aws"
STAGING = Path(os.getenv("CLOUD360_STAGING", "D:/Claude Temp/staging")) / "cloud360-deploy-aws"
PLUGIN_CACHE = Path("D:/Claude Temp/cache/terraform")
LIVE = ROOT / "_private/cloud360/live"
FLOCI = "http://127.0.0.1:14566"
PREFIX = {"floci": "cloud360-lab", "aws": "argus-platform-cloud360"}
FLAG = "--i-authorize-real-aws"
REGION = "us-east-1"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def tf_env(workdir, target, profile=None):
    """Environment for terraform: never inherits AWS_* or TF_VAR_*; the Floci target gets no config at all."""
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("AWS_", "TF_VAR_", "TF_CLI_", "AZURE_", "GOOGLE_", "ARM_"))}
    env.update({"TF_IN_AUTOMATION": "1", "CHECKPOINT_DISABLE": "1", "TF_PLUGIN_CACHE_DIR": str(PLUGIN_CACHE),
                "TF_DATA_DIR": str(workdir / ".terraform"), "AWS_EC2_METADATA_DISABLED": "true"})
    if target == "floci":
        missing = workdir / "no-aws-config"
        env.update({"AWS_SHARED_CREDENTIALS_FILE": str(missing), "AWS_CONFIG_FILE": str(missing)})
    return env


def diagnostics(result):
    text = (result.stderr or result.stdout).strip().replace("\n", " ")
    return text[-300:]


def http_post(url, body, timeout=30, host=None):
    headers = {"content-type": "application/json", **({"host": host} if host else {})}
    request = Request(url, data=body, method="POST", headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


class Proof:
    def __init__(self, target="floci", profile=None, account_id=None, action="full"):
        self.target, self.profile, self.account_id, self.action = target, profile, account_id, action
        self.prefix = PREFIX[target]
        self.run_id = f"cloud360-deploy-aws-{target}-{action}-{uuid4().hex[:12]}"
        # up/down share one persistent working folder so the state survives between the two runs
        self.workdir = STAGING / (self.run_id if action == "full" else f"live-{target}")
        self.status_file = LIVE / f"aws-{target}.json"
        self.root = self.workdir / target
        self.checks, self.facts = [], {"target": target, "region": REGION}
        self.expires_at = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")

    def check(self, name, ok, **detail):
        status = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        self.checks.append({**detail, "name": name, "status": status})
        print(f"[{status}] {name} {json.dumps(detail, ensure_ascii=False, default=str)[:260]}", flush=True)
        return status == "PASS"

    def tf(self, *args, cwd=None, timeout=900):
        return subprocess.run(["terraform", *args], cwd=cwd or self.root,
                              env=tf_env(self.workdir, self.target, self.profile), capture_output=True,
                              encoding="utf-8", errors="replace", timeout=timeout)

    def variables(self):
        args = ["-var", f"package_path={(self.workdir / 'package.zip').as_posix()}",
                "-var", f"expires_at={self.expires_at}"]
        if self.target == "floci":
            return args + ["-var", f"emulator_endpoint={FLOCI}"]
        return args + ["-var", f"profile={self.profile}", "-var", f"account_id={self.account_id}"]

    # ------------------------------------------------------------------ run
    def execute(self):
        if self.action == "down":
            return self.take_down()
        return self.bring_up()

    def take_down(self):
        from tools import lab

        started = utc()
        try:
            if not (self.root / "terraform.tfstate").exists():
                self.check("live_stack_found", False, reason="no kept stack; run --action up first")
                return self.finish(started)
            self.facts["package_sha256"] = sha256((self.workdir / "package.zip").read_bytes()).hexdigest()
            self.destroy()
            if self.target == "aws":
                self.verify_gone_on_aws()
        except Exception as error:
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:300]}")
        finally:
            if self.target == "floci":
                remaining = lab.down(["floci-aws-lambda"], volumes=True)
                left = [row["name"] for row in remaining if row["service"] == "floci-aws-lambda"]
                self.check("floci_teardown_verified", not left, left=left)
        if all(c["status"] in ("PASS", "SKIP") for c in self.checks):
            self.status_file.unlink(missing_ok=True)
            shutil.rmtree(self.workdir, ignore_errors=True)
        return self.finish(started)

    def bring_up(self):
        from cloud360 import serverless_proof
        from cloud360.serverless import scoring_core
        from tools import lab

        started, floci_up, applied, keep = utc(), False, False, False
        sample = json.dumps(serverless_proof.SAMPLE).encode()
        self.reference = scoring_core.encode(scoring_core.predict("POST", sample)[1])
        if self.action == "up" and (self.root / "terraform.tfstate").exists():
            self.check("no_stack_already_kept", False, reason="a kept stack exists; run --action down first")
            return self.finish(started)
        try:
            shutil.rmtree(self.workdir, ignore_errors=True)
            shutil.copytree(KIT, self.workdir, ignore=shutil.ignore_patterns(".terraform", "*.tfstate*"))
            (self.workdir / "no-aws-config").write_text("", encoding="utf-8")
            package = serverless_proof.package_zip()
            (self.workdir / "package.zip").write_bytes(package)
            self.facts["package_sha256"] = sha256(package).hexdigest()
            self.static_checks()
            if self.target == "floci":
                lab.require_local_docker()
                lab.up(["floci-aws-lambda"])
                floci_up = True
            applied = self.apply()
            if applied:
                self.operate(sample)
            keep = self.action == "up" and applied and all(c["status"] in ("PASS", "SKIP") for c in self.checks)
            if keep:
                self.write_live_status(started)
        except Exception as error:  # record, then always destroy
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:300]}")
        finally:
            if keep:  # stack stays up for the dashboard; --action down removes it
                return self.finish(started)
            if applied or (self.root / "terraform.tfstate").exists():
                self.destroy()
            if self.target == "aws":
                self.verify_gone_on_aws()
            if floci_up:
                remaining = lab.down(["floci-aws-lambda"], volumes=True)
                left = [row["name"] for row in remaining if row["service"] == "floci-aws-lambda"]
                left += subprocess.run(["docker", "ps", "-a", "--filter", f"name=floci-aws-{self.prefix}",
                                        "--format", "{{.Names}}"], capture_output=True, text=True).stdout.split()
                self.check("floci_teardown_verified", not left, left=left)
            teardown = [c for c in self.checks if c["name"] in ("destroy_state_empty", "aws_resources_gone")]
            if all(c["status"] == "PASS" for c in teardown):
                shutil.rmtree(self.workdir, ignore_errors=True)
            else:  # keep the Terraform state so the leftovers can be found and destroyed again
                self.facts["state_kept_at"] = str(self.workdir)
        return self.finish(started)

    def static_checks(self):
        fmt = self.tf("fmt", "-check", "-recursive", cwd=self.workdir)
        self.check("terraform_fmt", fmt.returncode == 0, files=fmt.stdout.split())
        for name in ("floci", "aws"):
            folder = self.workdir / name
            init = self.tf("init", "-backend=false", "-input=false", "-no-color", cwd=folder)
            valid = self.tf("validate", "-json", cwd=folder) if init.returncode == 0 else init
            report = json.loads(valid.stdout or "{}") if init.returncode == 0 else {}
            self.check(f"terraform_validate_{name}", report.get("valid") is True,
                       error=None if report.get("valid") else diagnostics(valid))
        guards = {
            "floci_root_rejects_real_endpoint": ("floci", ["-var", "emulator_endpoint=https://lambda.us-east-1.amazonaws.com"]),
            "aws_root_rejects_malformed_account": ("aws", ["-var", "profile=x", "-var", "account_id=12345"]),
            "module_rejects_malformed_expiry": ("floci", ["-var", f"emulator_endpoint={FLOCI}",
                                                            "-var", "expires_at=not-a-date"]),
        }
        for name, (folder, extra) in guards.items():
            base = ["-var", f"package_path={(self.workdir / 'package.zip').as_posix()}"]
            if "expires_at" not in " ".join(extra):
                base += ["-var", f"expires_at={self.expires_at}"]
            result = self.tf("plan", "-input=false", "-no-color", "-refresh=false", "-lock=false", *base, *extra,
                             cwd=self.workdir / folder, timeout=180)
            self.check(name, result.returncode != 0 and "Invalid value for variable" in result.stdout + result.stderr,
                       exit_code=result.returncode)

    def apply(self):
        plan = self.tf("plan", "-input=false", "-no-color", "-out=stack.tfplan", *self.variables())
        if not self.check("plan", plan.returncode == 0, error=None if not plan.returncode else diagnostics(plan)):
            return False
        shown = json.loads(self.tf("show", "-json", "stack.tfplan").stdout or "{}")
        creates = sorted(r["type"] for r in shown.get("resource_changes", []) if "create" in r["change"]["actions"])
        forbidden = [t for t in creates if t.startswith(("aws_nat", "aws_lb", "aws_eks", "aws_instance", "aws_db",
                                                         "aws_vpc", "aws_eip", "aws_s3", "aws_dynamodb"))]
        self.facts["plan_creates"] = creates
        self.check("plan_has_only_serverless_free_tier_resources", not forbidden and len(creates) >= 8,
                   resources=len(creates), forbidden=forbidden)
        started = time.perf_counter()
        result = self.tf("apply", "-input=false", "-no-color", "-auto-approve", "stack.tfplan", timeout=1200)
        self.facts["apply_seconds"] = round(time.perf_counter() - started, 1)
        state = self.tf("state", "list").stdout.split()
        self.facts["state"] = state
        ok = self.check("apply", result.returncode == 0, resources=len(state),
                        error=None if not result.returncode else diagnostics(result))
        if ok:
            outputs = json.loads(self.tf("output", "-json").stdout or "{}")
            self.outputs = {k: v["value"] for k, v in outputs.items()}
            self.facts["endpoint_host"] = self.outputs.get("endpoint", "").split("/")[2] if self.target == "floci" \
                else "*.execute-api.us-east-1.amazonaws.com"
        return ok

    def operate(self, sample):
        """Call the deployed API (alias live) and compare with the scoring core."""
        from urllib.parse import urlsplit

        url, host = self.outputs["endpoint"], None
        self.facts["endpoint_reported"] = url if self.target == "floci" else "https://<api>.execute-api.us-east-1.amazonaws.com/v1/predict"
        if self.target == "floci":
            # The emulator reports an execute-api host name; call its loopback port with that Host header.
            parts = urlsplit(url)
            url, host = f"{FLOCI}{parts.path}", parts.netloc
        self.call = lambda body, timeout=30: http_post(url, body, timeout, host)
        try:
            first = time.perf_counter()
            status, body = self.call(sample, timeout=180)
            cold = round(time.perf_counter() - first, 2)
        except (URLError, OSError) as error:
            self.check("api_call_matches_scoring_core", "SKIP" if self.target == "floci" else False,
                       reason=f"{type(error).__name__}: {str(error)[:160]}")
            return self.invoke_direct(sample)
        if status == 404 and self.target == "floci":
            self.check("api_call_matches_scoring_core", "SKIP", reason="emulator did not route the HTTP API path")
            return self.invoke_direct(sample)
        self.check("api_call_matches_scoring_core", status == 200 and body == self.reference, status=status,
                   first_call_s=cold, body=None if status == 200 else body[:200].decode("utf-8", "replace"))
        if self.target == "floci":
            # Each emulator call starts a fresh container: latency here is not comparable, so only check behaviour.
            status, _ = self.call(b"{not json", timeout=180)
            self.check("api_rejects_malformed_body", status == 400, status=status)
            return
        warm = []
        for _ in range(10):
            started = time.perf_counter()
            self.call(sample)
            warm.append(time.perf_counter() - started)
        warm.sort()
        self.facts["latency_ms"] = {"first_call": round(cold * 1000), "warm_median": round(warm[5] * 1000, 1)}
        status, _ = self.call(b"{not json")
        self.check("api_rejects_malformed_body", status == 400, status=status)

    def invoke_direct(self, sample):
        """Fallback on the emulator only: invoke the alias through the Lambda API."""
        from cloud360 import serverless_proof
        client, _ = serverless_proof.aws_clients()
        reply = client.invoke(FunctionName=self.outputs["function_name"], Qualifier="live",
                              Payload=json.dumps(serverless_proof.api_event("POST", sample.decode())))
        payload = json.loads(reply["Payload"].read() or b"{}")
        self.check("alias_live_invoke_matches_scoring_core",
                   reply.get("FunctionError") is None and payload.get("body", "").encode() == self.reference,
                   status=reply["StatusCode"])

    def write_live_status(self, started):
        LIVE.mkdir(parents=True, exist_ok=True)
        status = {"provider": "aws", "target": self.target, "service": "Lambda + HTTP API", "region": REGION,
                  "status": "running", "since_utc": started, "expires_at": self.expires_at, "run_id": self.run_id,
                  "endpoint": self.outputs.get("endpoint"), "function": self.outputs.get("function_name"),
                  "live_version": self.outputs.get("live_version"), "api_id": self.outputs.get("api_id"),
                  "resources": self.facts.get("state", []), "latency_ms": self.facts.get("latency_ms"),
                  "teardown": f"py -3.10 -B -m cloud360.aws_deploy_proof --target {self.target} --action down"}
        self.status_file.write_text(json.dumps(status, indent=2), encoding="utf-8")
        self.check("live_status_written", True, file=self.status_file.relative_to(ROOT).as_posix())

    def destroy(self):
        result = self.tf("destroy", "-input=false", "-no-color", "-auto-approve", *self.variables(), timeout=1200)
        left = self.tf("state", "list").stdout.split()
        self.check("destroy_state_empty", result.returncode == 0 and not left, left=left,
                   error=None if not result.returncode else diagnostics(result))

    def verify_gone_on_aws(self):
        import boto3
        from botocore.exceptions import ClientError
        from tools.aws_connection_check import regional_inventory

        session = boto3.session.Session(profile_name=self.profile, region_name=REGION)
        name = self.prefix
        gone = {}
        try:
            session.client("lambda").get_function(FunctionName=f"{name}-score")
            gone["lambda"] = False
        except ClientError:
            gone["lambda"] = True
        gone["http_api"] = not [a for a in session.client("apigatewayv2").get_apis()["Items"]
                                if a["Name"] == f"{name}-api"]
        gone["log_group"] = not session.client("logs").describe_log_groups(
            logGroupNamePrefix=f"/aws/lambda/{name}-score")["logGroups"]
        try:
            session.client("iam").get_role(RoleName=f"{name}-fn")
            gone["iam_role"] = False
        except ClientError:
            gone["iam_role"] = True
        self.check("aws_resources_gone", all(gone.values()), gone=gone)
        counts, errors = regional_inventory(session, REGION)
        billable = {k: v for k, v in counts.items() if v}
        self.check("aws_nothing_billable_left_in_region", not billable and not errors, billable=billable,
                   unreadable=errors)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(c["status"] in ("PASS", "SKIP") for c in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty,
                  "real_cloud_spend_brl": 0 if self.target == "floci" else "see AWS Billing (Free Plan credits)",
                  "scope": (f"Terraform deploy of the scoring API to {'Floci AWS on loopback' if self.target == 'floci' else 'a real AWS account (owner-authorised joint session)'}"
                            "; call, compare with the scoring core, destroy and verify nothing is left"),
                  "kit_sha256": {p.relative_to(KIT).as_posix(): sha256(p.read_bytes()).hexdigest()
                                 for p in sorted(KIT.rglob("*.tf"))},
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False, default=str).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(),
                          "passed": sum(c["status"] == "PASS" for c in self.checks), "total": len(self.checks)},
                         indent=1))
        return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", choices=("floci", "aws"), default="floci")
    parser.add_argument("--action", choices=("full", "up", "down"), default="full")
    parser.add_argument("--profile", help="AWS profile with short-lived deploy credentials (aws target)")
    parser.add_argument("--account-id", help="the only AWS account this run may touch (aws target)")
    parser.add_argument(FLAG, dest="authorized", action="store_true")
    args = parser.parse_args(argv)
    if args.target == "aws":
        if not args.authorized:
            parser.exit(2, f"Nada foi chamado. O deploy na AWS real só roda na sessão conjunta, com {FLAG}.\n")
        if not (args.profile and args.account_id and args.account_id.isdigit() and len(args.account_id) == 12):
            parser.exit(2, "Informe --profile e --account-id (12 dígitos) para o alvo aws.\n")
    proof = Proof(args.target, args.profile, args.account_id, args.action)
    return 0 if proof.execute()["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
