"""Deploy, operate and destroy the scoring API on Azure Functions, proving nothing is left behind.

  py -3.10 -B -m cloud360.azure_deploy_proof                   # local package + host stand-in (default, R$ 0)
  py -3.10 -B -m cloud360.azure_deploy_proof --target azure --tenant <guid> --subscription <guid> \
      --i-authorize-real-azure                                  # joint session only

  --action full (default): up, call, tear down, verify in one run.
  --action up:   up and call, then KEEP it running and write _private/cloud360/live/azure-<target>.json
                 for the dashboard (expires the next day).
  --action down: delete the resource group and verify it no longer exists; removes the status file.

Package (cloud360/serverless/azure_function + adapters.py + scoring_core.py, zipped deterministically): the
Python v2 programming model with auth level FUNCTION. Local: the unmodified function_app.py runs under a
documented host stand-in (azure_local_host.py) in a hardened container; a call without the key must get 401.
Real: one resource group `cloud360-lab-rg` holds a TLS 1.2 storage account without public blob access and a
Linux Function App on the Consumption plan with Application Insights off. The active tenant and subscription
must equal --tenant and --subscription before anything is created or deleted; any other directory is refused.

Credentials: only the owner's interactive `az login`. The function key is read into memory for the calls and
never written to evidence or to the status file. Service-principal variables are stripped from the environment.
"""

import argparse
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import string
import subprocess
import time
import zipfile

from cloud360 import serverless_proof
from cloud360.deploy_common import ROOT, STAGING, Recorder, clean_env, http, tail, utc
from cloud360.serverless import scoring_core

EVIDENCE = ROOT / "_private/cloud360/evidence/deploy_azure"
CODE = ROOT / "cloud360/serverless"
FUNCTION = CODE / "azure_function"
HOST = CODE / "azure_local_host.py"
PACKAGE = {"function_app.py": FUNCTION, "host.json": FUNCTION, "requirements.txt": FUNCTION,
           "adapters.py": CODE, "scoring_core.py": CODE}
FLAG = "--i-authorize-real-azure"
REGION = "eastus"
GROUP = "cloud360-lab-rg"
RESOURCE_PROVIDERS = ("Microsoft.Storage", "Microsoft.Web")  # a new subscription has them NotRegistered
CONTAINER = "cloud360-azure-local-scoring"
LOCAL_PORT = 19110
GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def az_path():
    found = shutil.which("az") or shutil.which("az.cmd")
    fallback = Path(r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd")
    return found or (str(fallback) if fallback.exists() else "az")


def masked(value):
    return (value or "")[:4] + "***"


def account_matches(account, tenant, subscription):
    """Refuse unless the active az account is exactly the expected tenant and subscription (case-insensitive)."""
    if not isinstance(account, dict):
        return False, "no active az account"
    if str(account.get("tenantId", "")).lower() != tenant.lower():
        return False, "active tenant is not the expected directory"
    if str(account.get("id", "")).lower() != subscription.lower():
        return False, "active subscription is not the expected one"
    if account.get("state") not in (None, "Enabled"):
        return False, f"subscription state is {account.get('state')}"
    return True, "tenant and subscription match"


def package_zip():
    """Deterministic zip: fixed timestamps and order, so the hash identifies the code."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, folder in sorted(PACKAGE.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, (folder / name).read_bytes())
    return buffer.getvalue()


def storage_command(name, subscription, expires_at):
    return ["storage", "account", "create", "--name", name, "--resource-group", GROUP, "--location", REGION,
            "--sku", "Standard_LRS", "--kind", "StorageV2", "--min-tls-version", "TLS1_2",
            "--allow-blob-public-access", "false", "--https-only", "true",
            "--tags", "project=cloud360", f"expires-at={expires_at}", "--subscription", subscription, "-o", "none"]


def functionapp_command(name, storage, subscription, expires_at):
    """Linux Consumption plan (pay per execution, free monthly grant), Python 3.11, Application Insights off."""
    return ["functionapp", "create", "--name", name, "--resource-group", GROUP, "--storage-account", storage,
            "--consumption-plan-location", REGION, "--os-type", "Linux", "--runtime", "python",
            "--runtime-version", "3.11", "--functions-version", "4", "--disable-app-insights", "true",
            "--https-only", "true", "--tags", "project=cloud360", f"expires-at={expires_at}",
            "--subscription", subscription, "-o", "none"]


def suffix():
    return "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(6))


class Proof:
    def __init__(self, target="local", tenant=None, subscription=None, action="full"):
        scope = ("Azure Functions package under a documented host stand-in in a hardened container on loopback"
                 if target == "local" else
                 "Function App on the Consumption plan in a real Azure subscription (owner-authorised, pinned tenant)")
        self.rec = Recorder("azure", target, action, EVIDENCE, scope + "; call, compare with the scoring core, tear down")
        self.target, self.tenant, self.subscription, self.action = target, tenant, subscription, action
        # a kept local container mounts the package from staging, so up/down share a folder that outlives the run
        self.workdir = STAGING / ("live-azure-local" if target == "local" and action != "full" else self.rec.run_id)
        self.az = az_path()
        sample = json.dumps(serverless_proof.SAMPLE).encode()
        self.sample, self.reference = sample, scoring_core.encode(scoring_core.predict("POST", sample)[1])
        if target == "azure":
            self.rec.facts.update({"tenant": masked(tenant), "subscription": masked(subscription)})

    # ------------------------------------------------------------------ helpers
    def run(self, *args, timeout=900, env=None):
        return subprocess.run(list(args), capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                              env=env or clean_env({"AZURE_CORE_COLLECT_TELEMETRY": "false"}))

    def a(self, *args, timeout=900):
        return self.run(self.az, *args, "--only-show-errors", timeout=timeout)

    def docker(self, *args, timeout=600, env=None):
        return self.run("docker", *args, timeout=timeout, env=env)

    # ------------------------------------------------------------------ flow
    def execute(self):
        started = utc()
        try:
            if self.action == "down":
                if self.target == "local" or self.pinned():
                    self.take_down()
            else:
                self.bring_up(started)
        finally:
            if self.target != "local" or self.action == "full":
                shutil.rmtree(self.workdir, ignore_errors=True)
        kit = [folder / name for name, folder in sorted(PACKAGE.items())] + [HOST, Path(__file__)]
        return self.rec.finish(started, 0 if self.target == "local" else "covered by the free-trial credit; spending limit on",
                               kit_files=kit)

    def package(self):
        shutil.rmtree(self.workdir, ignore_errors=True)
        data = package_zip()
        from hashlib import sha256

        self.workdir.mkdir(parents=True, exist_ok=True)
        path = self.workdir / "function.zip"
        path.write_bytes(data)
        with zipfile.ZipFile(path) as archive:
            names = sorted(archive.namelist())
            archive.extractall(self.workdir / "package")
        self.rec.facts.update({"package_sha256": sha256(data).hexdigest(), "package_files": names})
        self.rec.check("package_has_the_five_files", names == sorted(PACKAGE), files=names)
        return path

    def bring_up(self, started):
        if self.action == "up" and self.rec.status_file.exists():
            self.rec.check("no_stack_already_kept", False, reason="a kept stack exists; run --action down first")
            return
        if self.target == "azure" and not self.pinned():
            return  # nothing created: wrong directory or subscription
        keep, created = False, False
        try:
            path = self.package()
            if self.target == "local":
                self.in_process()
                url, key = self.start_local()
            else:
                created = True
                url, key = self.start_real(path)
            if url:
                self.operate(url, key)
            keep = self.action == "up" and url is not None and self.rec.ok()
            if keep:
                self.write_live(started, url)
        except Exception as error:  # record, then always tear down
            self.rec.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:300]}")
        finally:
            if not keep and (self.target == "local" or created):
                self.take_down()

    def pinned(self):
        shown = self.a("account", "show", "-o", "json", timeout=120)
        try:
            account = json.loads(shown.stdout) if shown.returncode == 0 else None
        except ValueError:
            account = None
        ok, reason = account_matches(account, self.tenant, self.subscription)
        return self.rec.check("tenant_and_subscription_pinned", ok, reason=reason,
                              error=None if shown.returncode == 0 else tail(shown))

    def in_process(self):
        """Import the unmodified function_app.py with the stub and exercise the route without any container."""
        import importlib
        import sys

        sys.path.insert(0, str(CODE))
        try:
            import azure_local_host

            func = azure_local_host.install_stub()
            sys.path.insert(0, str(self.workdir / "package"))
            sys.modules.pop("function_app", None)
            sys.modules.pop("adapters", None)
            module = importlib.import_module("function_app")
            dispatch = azure_local_host.dispatch
            results = {"ok": dispatch(module.app, func, "POST", "/api/v1/predict", self.sample, "k", "k"),
                       "malformed": dispatch(module.app, func, "POST", "/api/v1/predict", b"{x", "k", "k"),
                       "get": dispatch(module.app, func, "GET", "/api/v1/predict", b"", "k", "k"),
                       "nokey": dispatch(module.app, func, "POST", "/api/v1/predict", self.sample, None, "k")}
        finally:
            for name in ("function_app", "azure_local_host"):
                sys.modules.pop(name, None)
            sys.path[:] = [p for p in sys.path if p not in (str(CODE), str(self.workdir / "package"))]
        self.rec.check("in_process_route_matches_core", results["ok"][0] == 200 and results["ok"][2] == self.reference,
                       status=results["ok"][0])
        self.rec.check("in_process_statuses", (results["malformed"][0], results["get"][0], results["nokey"][0]) == (400, 405, 401),
                       malformed=results["malformed"][0], get=results["get"][0], no_key=results["nokey"][0])

    def start_local(self):
        key = secrets.token_urlsafe(24)
        self.docker("rm", "-f", CONTAINER)
        package = (self.workdir / "package").as_posix()
        # Docker Desktop cannot bind single files from the synced G: drive: stage the stand-in host next to the package
        host_dir = self.workdir / "host"
        host_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HOST, host_dir / HOST.name)
        result = self.docker("run", "-d", "--name", CONTAINER, *serverless_proof.HARDENING, "--user", "65534:65534",
                             "-e", "FUNCTION_KEY", "-e", "PYTHONDONTWRITEBYTECODE=1",
                             "-p", f"127.0.0.1:{LOCAL_PORT}:8080", "-v", f"{package}:/app:ro",
                             "-v", f"{host_dir.as_posix()}:/host:ro", "-w", "/app",
                             serverless_proof.RUN_IMAGE, "python", "-u", "/host/azure_local_host.py",
                             env=clean_env({"FUNCTION_KEY": key}))
        if not self.rec.check("container_started", result.returncode == 0, error=tail(result) if result.returncode else None):
            return None, None
        url = f"http://127.0.0.1:{LOCAL_PORT}/api/v1/predict"
        for _ in range(40):
            try:
                http("GET", url, timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        return url, key

    def start_real(self, path):
        states = {ns: self.a("provider", "show", "--namespace", ns, "--query", "registrationState", "-o", "tsv",
                             "--subscription", self.subscription, timeout=120).stdout.strip() for ns in RESOURCE_PROVIDERS}
        missing = [ns for ns, state in states.items() if state != "Registered"]
        if not self.rec.check("resource_providers_registered", not missing, states=states,
                              fix="az provider register --namespace <ns> --wait (free; a new subscription starts without them)"):
            return None, None
        expires = self.rec.expires_at
        group = self.a("group", "create", "--name", GROUP, "--location", REGION, "--tags", "project=cloud360",
                       f"expires-at={expires}", "--subscription", self.subscription, "-o", "none")
        if not self.rec.check("resource_group_created", group.returncode == 0, error=tail(group) if group.returncode else None):
            return None, None
        storage, app = "c360lab" + suffix(), "c360-scoring-" + suffix()
        made = self.a(*storage_command(storage, self.subscription, expires))
        if not self.rec.check("storage_created", made.returncode == 0, error=tail(made) if made.returncode else None):
            return None, None
        made = self.a(*functionapp_command(app, storage, self.subscription, expires))
        if not self.rec.check("function_app_created", made.returncode == 0, error=tail(made) if made.returncode else None):
            return None, None
        deployed = self.a("functionapp", "deployment", "source", "config-zip", "--resource-group", GROUP,
                          "--name", app, "--src", str(path), "--build-remote", "true",
                          "--subscription", self.subscription, "-o", "none", timeout=1800)
        if not self.rec.check("package_deployed", deployed.returncode == 0, error=tail(deployed) if deployed.returncode else None):
            return None, None
        key = ""
        for _ in range(12):
            listed = self.a("functionapp", "keys", "list", "--resource-group", GROUP, "--name", app,
                            "--query", "functionKeys.default", "-o", "tsv", "--subscription", self.subscription)
            key = listed.stdout.strip()
            if key:
                break
            time.sleep(10)
        if not self.rec.check("function_key_available", bool(key)):
            return None, None
        url = f"https://{app}.azurewebsites.net/api/v1/predict"
        self.rec.facts["endpoint_reported"] = "https://c360-scoring-<suffix>.azurewebsites.net/api/v1/predict"
        deadline = time.time() + 240
        while time.time() < deadline:  # cold start after a remote build
            try:
                status, _ = http("POST", url, self.sample, {"x-functions-key": key}, timeout=60)
                if status == 200:
                    break
            except OSError:
                pass
            time.sleep(10)
        status, _ = http("POST", url, self.sample, timeout=60)
        self.rec.check("call_without_key_refused", status == 401, status=status)
        return url, key

    def operate(self, url, key):
        headers = {"x-functions-key": key} if key else {}
        first = time.perf_counter()
        status, body = http("POST", url, self.sample, headers, timeout=120)
        cold = round(time.perf_counter() - first, 2)
        self.rec.check("api_call_matches_scoring_core", status == 200 and body == self.reference, status=status,
                       first_call_s=cold, body=None if status == 200 else body[:200].decode("utf-8", "replace"))
        status, _ = http("POST", url, b"{not json", headers)
        self.rec.check("api_rejects_malformed_body", status == 400, status=status)
        status, _ = http("GET", url, None, headers)
        self.rec.check("api_rejects_other_methods", status == 405, status=status)
        if self.target == "local":
            status, _ = http("POST", url, self.sample)
            self.rec.check("call_without_key_refused", status == 401, status=status)
        warm = []
        for _ in range(10):
            started = time.perf_counter()
            http("POST", url, self.sample, headers)
            warm.append(time.perf_counter() - started)
        warm.sort()
        self.rec.facts["latency_ms"] = {"first_call": round(cold * 1000), "warm_median": round(warm[5] * 1000, 1)}

    def write_live(self, started, url):
        teardown = f"py -3.10 -B -m cloud360.azure_deploy_proof --target {self.target} --action down"
        if self.target == "local":
            self.rec.write_live("Azure Functions (pacote real, host simulado)", "loopback", started, url,
                                [f"docker container {CONTAINER}"], teardown, self.rec.facts.get("latency_ms"))
        else:
            self.rec.write_live("Functions (Consumption)", REGION, started, self.rec.facts["endpoint_reported"],
                                [f"resourceGroups/{GROUP}", "Microsoft.Storage/storageAccounts/c360lab*",
                                 "Microsoft.Web/sites/c360-scoring-*", "Microsoft.Web/serverfarms (Consumption)"],
                                teardown + f" --tenant <guid> --subscription <guid> {FLAG}",
                                self.rec.facts.get("latency_ms"), console="https://portal.azure.com/#browse/resourcegroups")

    def take_down(self):
        if self.target == "local":
            if "running" in self.docker("inspect", "-f", "{{.State.Status}}", CONTAINER).stdout:
                self.docker("stop", "-t", "10", CONTAINER, timeout=60)
                logs = self.docker("logs", CONTAINER)
                code = self.docker("inspect", "-f", "{{.State.ExitCode}}", CONTAINER).stdout.strip()
                self.rec.check("graceful_shutdown_on_sigterm", "graceful shutdown" in logs.stdout + logs.stderr and code == "0",
                               exit_code=code)
            self.docker("rm", "-f", CONTAINER)
            left = self.docker("ps", "-a", "--filter", f"name={CONTAINER}", "--format", "{{.Names}}").stdout.split()
            gone = self.rec.check("local_teardown_verified", not left, left=left)
            live_copy = STAGING / "live-azure-local"
            if gone:
                shutil.rmtree(live_copy, ignore_errors=True)
        else:
            self.a("group", "delete", "--name", GROUP, "--yes", "--subscription", self.subscription, timeout=1800)
            exists = self.a("group", "exists", "--name", GROUP, "--subscription", self.subscription, timeout=120)
            gone = self.rec.check("azure_teardown_verified", exists.returncode == 0 and exists.stdout.strip() == "false",
                                  exists=exists.stdout.strip() or tail(exists))
        if gone:
            self.rec.status_file.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", choices=("local", "azure"), default="local")
    parser.add_argument("--action", choices=("full", "up", "down"), default="full")
    parser.add_argument("--tenant", help="the only Azure directory (tenant id) this run may use (azure target)")
    parser.add_argument("--subscription", help="the only subscription id this run may use (azure target)")
    parser.add_argument(FLAG, dest="authorized", action="store_true")
    args = parser.parse_args(argv)
    if args.target == "azure":
        if not args.authorized:
            parser.exit(2, f"Nada foi chamado. O deploy na Azure real só roda na sessão conjunta, com {FLAG}.\n")
        if not (args.tenant and GUID.fullmatch(args.tenant) and args.subscription and GUID.fullmatch(args.subscription)):
            parser.exit(2, "Informe --tenant e --subscription (GUIDs) para o alvo azure.\n")
    proof = Proof(args.target, args.tenant, args.subscription, args.action)
    return 0 if proof.execute()["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
