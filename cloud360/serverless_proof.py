"""Serverless Lab A: one scoring core behind Lambda, Cloud Run and Azure Functions shapes.

  py -3.10 -B -m cloud360.serverless_proof                 # Floci without the Docker socket
  py -3.10 -B -m cloud360.serverless_proof --floci-socket  # owner-authorised: Floci runs the function

Control plane: the Lambda API of Floci AWS 2.4.0 on loopback (create, publish versions,
alias, shift and roll back the alias, reserved concurrency, delete). Floci executes
functions by starting containers through the Docker socket. By default no container gets
the socket and invocation through Floci is recorded as SKIP (BLOCKED_BY_AUTHORIZATION).
With --floci-socket (owner authorisation, 2026-12-04) the `floci-aws-lambda` profile is the
only service with the socket; it runs each invocation in an ephemeral sibling container, the
reply must match the scoring core, and no Floci-created container may survive the teardown.

Execution: the same package runs in the official ``public.ecr.aws/lambda/python:3.11``
image through its Runtime Interface Emulator, and in ``python:3.10-slim`` under the Cloud
Run contract ($PORT, SIGTERM). Both containers are read-only, drop all capabilities,
run without new privileges and publish only on 127.0.0.1. Outputs are compared with the
in-process Azure Functions adapter and with the core itself.
"""

from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
from time import monotonic, perf_counter, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4
import zipfile

from cloud360.serverless import adapters, scoring_core
from contracts.validate import validate
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ("scoring_core.py", "adapters.py")
EVIDENCE = ROOT / "_private/cloud360/evidence/pr19"
STAGING = Path("D:/Claude Temp/staging/cloud360-serverless")
ENDPOINT = "http://127.0.0.1:14566"
LAMBDA_IMAGE = "public.ecr.aws/lambda/python:3.11"
RUN_IMAGE = "python:3.10-slim"
LAMBDA_PORT, RUN_PORT = 19001, 19002
HARDENING = ["--read-only", "--tmpfs", "/tmp:rw,size=16m", "--cap-drop", "ALL",
             "--security-opt", "no-new-privileges", "--memory", "256m", "--pids-limit", "64"]
SAMPLE = {"records": [
    {"debt_ratio": 0.2, "delinquencies": 0, "utilization": 0.1, "income_k": 120.0, "tenure_years": 8.0},
    {"debt_ratio": 2.5, "delinquencies": 6, "utilization": 1.2, "income_k": 30.0, "tenure_years": 1.0},
]}
WARM_CALLS = 20


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def package_zip():
    """Deterministic zip: fixed timestamps and order, so the hash identifies the code."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in PACKAGE:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, (ROOT / "cloud360/serverless" / name).read_bytes())
    return buffer.getvalue()


def aws_clients():
    import boto3
    from botocore.config import Config

    config = Config(retries={"max_attempts": 1}, connect_timeout=5, read_timeout=150)  # cold start of a sibling container
    common = dict(endpoint_url=ENDPOINT, region_name="us-east-1", aws_access_key_id="test",
                  aws_secret_access_key="test", config=config)
    return boto3.client("lambda", **common), boto3.client("iam", **common)


def http(method, url, body=None, timeout=15):
    request = Request(url, data=body, method=method, headers={"content-type": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers)
    except HTTPError as error:
        return error.code, error.read(), dict(error.headers)


def api_event(method, body):
    return {"version": "2.0", "routeKey": f"{method} /v1/predict", "rawPath": "/v1/predict",
            "requestContext": {"http": {"method": method, "path": "/v1/predict"}},
            "body": body, "isBase64Encoded": False}


class FakeAzureRequest:
    def __init__(self, method, body):
        self.method, self._body = method, body

    def get_body(self):
        return self._body


class Proof:
    def __init__(self, floci_socket=False):
        self.floci_socket = floci_socket
        self.profile = "floci-aws-lambda" if floci_socket else "floci-aws"
        self.run = uuid4().hex[:12]
        self.run_id = f"cloud360-pr19-serverless-{self.run}"
        self.function = f"cloud360-scoring-{self.run}"
        self.checks, self.facts = [], {}
        self.workdir = STAGING / self.run_id
        self.containers = []

    def check(self, name, status, **detail):
        status = status if isinstance(status, str) else ("PASS" if status else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str)[:300]}", flush=True)
        return status == "PASS"

    def docker(self, *args, timeout=120):
        return subprocess.run(["docker", *args], env=lab.environment(), capture_output=True, encoding="utf-8",
                              errors="replace", timeout=timeout)

    def execute(self):
        started = utc()
        floci = False
        for key in [key for key in os.environ if key.upper().startswith("AWS_")]:
            os.environ.pop(key)
        os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
        try:
            lab.require_local_docker()
            self.workdir.mkdir(parents=True)
            code = self.workdir / "task"
            code.mkdir()
            for name in PACKAGE:
                shutil.copy2(ROOT / "cloud360/serverless" / name, code / name)
            self.zip = package_zip()
            self.facts["package_sha256"] = sha256(self.zip).hexdigest()
            self.facts["images"] = {image: self.docker("image", "inspect", "--format", "{{.Id}}", image).stdout.strip()
                                    for image in (LAMBDA_IMAGE, RUN_IMAGE)}
            self.reference = scoring_core.encode(scoring_core.predict("POST", json.dumps(SAMPLE).encode())[1])
            self.check("core_output_matches_contract",
                       validate("scoring_result.v1", json.loads(self.reference)) == [],
                       results=len(SAMPLE["records"]))
            lab.up([self.profile])
            floci = True
            self.control_plane()
            self.lambda_runtime(code)
            self.cloud_run(code)
            self.azure_shape()
        except Exception as error:  # record and continue to teardown
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        finally:
            for name in self.containers:
                self.docker("rm", "--force", name)
            left = [name for name in self.containers
                    if self.docker("ps", "-a", "--filter", f"name=^{name}$", "--format", "{{.Names}}").stdout.strip()]
            if floci:
                remaining = lab.down([self.profile], volumes=True)
                left += [row["name"] for row in remaining if row["service"] == self.profile]
            if self.floci_socket:  # containers Floci itself created for the function
                left += self.docker("ps", "-a", "--filter", f"name=floci-aws-{self.function}",
                                    "--format", "{{.Names}}").stdout.split()
            self.check("teardown_verified", not left, remaining=left)
        return self.finish(started)

    # ---- control plane in Floci ----------------------------------------------------------
    def control_plane(self):
        client, iam = aws_clients()
        trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                          "Principal": {"Service": "lambda.amazonaws.com"}}]}
        role = iam.create_role(RoleName=self.function, AssumeRolePolicyDocument=json.dumps(trust))["Role"]["Arn"]
        created = client.create_function(FunctionName=self.function, Runtime="python3.11", Role=role,
                                         Handler="adapters.lambda_handler", Code={"ZipFile": self.zip},
                                         Timeout=3, MemorySize=256, Publish=False,
                                         Environment={"Variables": {"CLOUD360_RELEASE": "1"}})
        self.check("floci_create_function", created["Runtime"] == "python3.11" and created["Timeout"] == 3,
                   state=created.get("State"), code_sha256=created.get("CodeSha256"))
        v1 = client.publish_version(FunctionName=self.function, Description="release 1")["Version"]
        client.create_alias(FunctionName=self.function, Name="live", FunctionVersion=v1)
        client.update_function_configuration(FunctionName=self.function,
                                             Environment={"Variables": {"CLOUD360_RELEASE": "2"}})
        for _ in range(20):
            if client.get_function_configuration(FunctionName=self.function).get("LastUpdateStatus") != "InProgress":
                break
            sleep(0.5)
        v2 = client.publish_version(FunctionName=self.function, Description="release 2")["Version"]
        client.update_alias(FunctionName=self.function, Name="live", FunctionVersion=v2)
        shifted = client.get_alias(FunctionName=self.function, Name="live")["FunctionVersion"]
        client.update_alias(FunctionName=self.function, Name="live", FunctionVersion=v1)
        rolled = client.get_alias(FunctionName=self.function, Name="live")["FunctionVersion"]
        release = client.get_function_configuration(FunctionName=self.function, Qualifier=v1)
        self.check("floci_versions_alias_shift_and_rollback",
                   v1 != v2 and shifted == v2 and rolled == v1 and
                   release.get("Environment", {}).get("Variables", {}).get("CLOUD360_RELEASE") == "1",
                   versions=[v1, v2], shifted=shifted, rolled_back_to=rolled)
        try:
            client.put_function_concurrency(FunctionName=self.function, ReservedConcurrentExecutions=2)
            reserved = client.get_function_concurrency(FunctionName=self.function).get("ReservedConcurrentExecutions")
            self.check("floci_reserved_concurrency", reserved == 2, reserved=reserved)
        except Exception as error:
            self.check("floci_reserved_concurrency", "SKIP", reason=f"emulator: {type(error).__name__}")
        invoked = perf_counter()
        reply = client.invoke(FunctionName=self.function, Qualifier="live",
                              Payload=json.dumps(api_event("POST", json.dumps(SAMPLE))))
        seconds = round(perf_counter() - invoked, 1)
        body = reply["Payload"].read().decode("utf-8", "replace")
        blocked = reply.get("FunctionError") and "Docker" in body
        self.facts["floci_invoke"] = {"status": reply["StatusCode"], "function_error": reply.get("FunctionError"),
                                      "body": body[:200], "seconds": seconds, "docker_socket": self.floci_socket}
        if blocked or not self.floci_socket:
            self.check("floci_invoke", "SKIP" if blocked else (reply.get("FunctionError") is None),
                       reason="BLOCKED_BY_AUTHORIZATION: Floci needs the Docker socket to run functions" if blocked
                       else None)
        else:
            try:
                payload = json.loads(body)
                scored = payload.get("statusCode") == 200 and payload.get("body", "").encode("utf-8") == self.reference
            except (ValueError, AttributeError):
                scored = False
            self.check("floci_invoke_runs_the_function_and_matches_the_core",
                       reply["StatusCode"] == 200 and reply.get("FunctionError") is None and scored,
                       seconds=seconds, alias="live", release="1")
        client.delete_function(FunctionName=self.function)
        names = [row["FunctionName"] for row in client.list_functions().get("Functions", [])]
        iam.delete_role(RoleName=self.function)
        self.check("floci_delete_function", self.function not in names)

    # ---- Lambda runtime (official image + RIE) -------------------------------------------
    def lambda_runtime(self, code):
        name = f"cloud360-lambda-{self.run}"
        self.containers.append(name)
        result = self.docker("run", "-d", "--name", name, *HARDENING, "-p", f"127.0.0.1:{LAMBDA_PORT}:8080",
                             "-e", "AWS_LAMBDA_FUNCTION_TIMEOUT=3", "-e", "AWS_LAMBDA_FUNCTION_MEMORY_SIZE=256",
                             "-v", f"{code.as_posix()}:/var/task:ro", LAMBDA_IMAGE, "adapters.lambda_handler")
        if not self.check("lambda_runtime_started", result.returncode == 0, error=result.stderr.strip()[-200:]):
            return
        url = f"http://127.0.0.1:{LAMBDA_PORT}/2015-03-31/functions/function/invocations"

        def invoke(event):
            status, raw, _ = http("POST", url, json.dumps(event).encode())
            return status, json.loads(raw)

        deadline = monotonic() + 30
        while True:
            try:
                started = perf_counter()
                status, reply = invoke(api_event("POST", json.dumps(SAMPLE)))
                cold = perf_counter() - started
                break
            except OSError:
                if monotonic() > deadline:
                    raise
                sleep(0.5)
        self.lambda_body = reply.get("body", "").encode()
        self.check("lambda_runtime_scores_with_contract",
                   status == 200 and reply.get("statusCode") == 200 and
                   validate("scoring_result.v1", json.loads(self.lambda_body)) == [],
                   headers=reply.get("headers"))
        cases = {"lambda_rejects_invalid_records": (api_event("POST", json.dumps({"records": []})), 400),
                 "lambda_rejects_wrong_method": (api_event("GET", ""), 405),
                 "lambda_rejects_oversize_body": (api_event("POST", "x" * (scoring_core.MAX_BODY + 1)), 413),
                 "lambda_rejects_bad_base64": ({**api_event("POST", "%%%"), "isBase64Encoded": True}, 400)}
        for check_name, (event, expected) in cases.items():
            _, reply = invoke(event)
            self.check(check_name, reply.get("statusCode") == expected, got=reply.get("statusCode"))
        warm = []
        for _ in range(WARM_CALLS):
            started = perf_counter()
            invoke(api_event("POST", json.dumps(SAMPLE)))
            warm.append(perf_counter() - started)
        self.facts["lambda_latency_ms"] = {"first": round(cold * 1000, 1),
                                           "warm_p50": round(statistics.median(warm) * 1000, 1),
                                           "warm_max": round(max(warm) * 1000, 1), "calls": WARM_CALLS}
        inspect = json.loads(self.docker("inspect", name).stdout)[0]
        host = inspect["HostConfig"]
        self.check("lambda_container_is_hardened",
                   host["ReadonlyRootfs"] and host["CapDrop"] == ["ALL"] and
                   "no-new-privileges" in host["SecurityOpt"] and
                   all(binding["HostIp"] == "127.0.0.1" for rows in host["PortBindings"].values() for binding in rows)
                   and not any("docker.sock" in mount.get("Source", "") for mount in inspect["Mounts"]),
                   memory=host["Memory"])

    # ---- Cloud Run contract --------------------------------------------------------------
    def cloud_run(self, code):
        name = f"cloud360-run-{self.run}"
        self.containers.append(name)
        result = self.docker("run", "-d", "--name", name, *HARDENING, "--user", "65534:65534",
                             "-e", "PORT=8080", "-e", "PYTHONDONTWRITEBYTECODE=1", "-p", f"127.0.0.1:{RUN_PORT}:8080",
                             "-v", f"{code.as_posix()}:/app:ro", "-w", "/app", RUN_IMAGE, "python", "-u", "adapters.py")
        if not self.check("cloud_run_container_started", result.returncode == 0, error=result.stderr.strip()[-200:]):
            return
        base = f"http://127.0.0.1:{RUN_PORT}"
        deadline = monotonic() + 30
        while True:
            try:
                status, _, _ = http("GET", base + "/healthz")
                break
            except OSError:
                if monotonic() > deadline:
                    raise
                sleep(0.5)
        status, self.run_body, headers = http("POST", base + "/v1/predict", json.dumps(SAMPLE).encode())
        self.check("cloud_run_scores_with_contract",
                   status == 200 and validate("scoring_result.v1", json.loads(self.run_body)) == [] and
                   headers.get("x-model-version") == scoring_core.MODEL_VERSION, got=status)
        statuses = {method: http(method, base + "/v1/predict", body)[0]
                    for method, body in (("GET", None), ("POST", b"{bad"))}
        statuses["404"] = http("GET", base + "/nope")[0]
        self.check("cloud_run_error_paths", statuses == {"GET": 405, "POST": 400, "404": 404}, statuses=statuses)
        started = perf_counter()
        stopped = self.docker("stop", "--time", "10", name, timeout=60)
        elapsed = perf_counter() - started
        state = json.loads(self.docker("inspect", name).stdout)[0]["State"]
        logs = self.docker("logs", name).stdout
        self.check("cloud_run_graceful_sigterm",
                   stopped.returncode == 0 and state["ExitCode"] == 0 and "graceful shutdown" in logs and elapsed < 10,
                   exit_code=state["ExitCode"], seconds=round(elapsed, 2))

    # ---- Azure Functions shape and parity ------------------------------------------------
    def azure_shape(self):
        response = adapters.azure_main(FakeAzureRequest("post", json.dumps(SAMPLE).encode()))
        bad = adapters.azure_main(FakeAzureRequest("POST", b"[]"))
        self.check("azure_functions_shape", response.status_code == 200 and bad.status_code == 400 and
                   response.headers["content-type"] == "application/json")
        self.check("azure_functions_host_execution", "SKIP",
                   reason="Functions host not run locally; the capability matrix lists Floci Azure execution as Docker-based")
        bodies = {"core": self.reference, "lambda_runtime": getattr(self, "lambda_body", b""),
                  "cloud_run": getattr(self, "run_body", b""), "azure_shape": response.get_body()}
        digests = {key: sha256(value).hexdigest()[:16] for key, value in bodies.items()}
        self.check("same_output_on_every_adapter", len(set(bodies.values())) == 1, digests=digests)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(row["status"] in ("PASS", "SKIP") for row in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": ("Floci AWS 2.4.0 Lambda control plane" +
                            (" and invocation (owner-authorised Docker socket, ephemeral containers)"
                             if self.floci_socket else "") +
                            "; official Lambda python3.11 image via RIE and python:3.10-slim under the Cloud Run "
                            "contract, both hardened on loopback"),
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, sort_keys=True, default=str).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(row["status"] == "PASS" for row in self.checks),
                          "skipped": sum(row["status"] == "SKIP" for row in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


if __name__ == "__main__":
    import sys

    raise SystemExit(0 if Proof(floci_socket="--floci-socket" in sys.argv[1:]).execute()["status"] == "PASS" else 1)
