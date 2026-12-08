"""Deploy, operate and destroy the scoring API on Google Cloud Run, proving nothing is left behind.

  py -3.10 -B -m cloud360.gcp_deploy_proof                     # local container, same image (default, R$ 0)
  py -3.10 -B -m cloud360.gcp_deploy_proof --target gcp --project <id> --i-authorize-real-gcp   # joint session only

  --action full (default): up, call, tear down, verify in one run.
  --action up:   up and call, then KEEP it running and write _private/cloud360/live/gcp-<target>.json
                 for the dashboard (expires the next day).
  --action down: tear down the kept service and verify nothing is left; removes the status file.

The image (cloud360/serverless/Dockerfile.cloudrun) carries the same scoring_core + adapters as the Lambda and
the Azure Function. Local: the container runs hardened on loopback and must answer byte for byte like the
scoring core, reject a malformed body and stop gracefully on SIGTERM. Real: a private Cloud Run service
(--no-allow-unauthenticated, min 0, max 1 instance) pulled from an Artifact Registry repository in the same
region; an unauthenticated call must be refused. Down deletes the service and the repository and lists both.

Credentials: only the owner's interactive `gcloud auth login`. Tokens are read into memory, passed to docker on
stdin with a throwaway DOCKER_CONFIG, and never written to evidence. GOOGLE_APPLICATION_CREDENTIALS is stripped.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from cloud360 import serverless_proof
from cloud360.deploy_common import ROOT, STAGING, Recorder, clean_env, http, tail, utc
from cloud360.serverless import scoring_core

EVIDENCE = ROOT / "_private/cloud360/evidence/deploy_gcp"
CODE = ROOT / "cloud360/serverless"
DOCKERFILE = CODE / "Dockerfile.cloudrun"
FLAG = "--i-authorize-real-gcp"
REGION = "us-central1"
SERVICE = "cloud360-scoring"
REPOSITORY = "cloud360-lab"
LOCAL_IMAGE = "cloud360-scoring:local"
CONTAINER = "cloud360-gcp-local-scoring"
LOCAL_PORT = 19100
IMAGE_LIMIT_MB = 500  # Artifact Registry free tier is 0.5 GB of storage
PROJECT_ID = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
REQUIRED_APIS = ("run.googleapis.com", "artifactregistry.googleapis.com")


def gcloud_path():
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
    return str(local) if local.exists() else (shutil.which("gcloud") or "gcloud")


def deploy_command(image, project, expires_at):
    """The Cloud Run deploy: private, scale to zero, one instance at most, short timeout, labelled to expire."""
    return ["run", "deploy", SERVICE, "--image", image, "--region", REGION, "--project", project,
            "--no-allow-unauthenticated", "--min-instances", "0", "--max-instances", "1", "--concurrency", "10",
            "--cpu", "1", "--memory", "256Mi", "--timeout", "10", "--ingress", "all",
            "--labels", f"project=cloud360,expires-at={expires_at}", "--quiet", "--format", "json"]


def image_path(project, tag):
    return f"{REGION}-docker.pkg.dev/{project}/{REPOSITORY}/{SERVICE}:{tag}"


class Proof:
    def __init__(self, target="local", project=None, action="full"):
        scope = ("Cloud Run image of the scoring API run hardened on loopback" if target == "local" else
                 "Private Cloud Run service from Artifact Registry in a real Google Cloud project (owner-authorised)")
        self.rec = Recorder("gcp", target, action, EVIDENCE, scope + "; call, compare with the scoring core, tear down")
        self.target, self.project, self.action = target, project, action
        self.workdir = STAGING / self.rec.run_id
        self.gcloud = gcloud_path()
        sample = json.dumps(serverless_proof.SAMPLE).encode()
        self.sample, self.reference = sample, scoring_core.encode(scoring_core.predict("POST", sample)[1])

    # ------------------------------------------------------------------ helpers
    def run(self, *args, timeout=600, stdin=None, env=None):
        return subprocess.run(list(args), capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                              input=stdin, env=env or clean_env())

    def g(self, *args, timeout=600):
        return self.run(self.gcloud, *args, "--quiet", timeout=timeout)

    def docker(self, *args, timeout=600, stdin=None, env=None):
        return self.run("docker", *args, timeout=timeout, stdin=stdin, env=env)

    # ------------------------------------------------------------------ flow
    def execute(self):
        started = utc()
        if self.action == "down":
            self.take_down()
        else:
            self.bring_up(started)
        return self.rec.finish(started, 0 if self.target == "local" else "see Cloud Billing (budget and Cloud Run cap)",
                               kit_files=(DOCKERFILE, CODE / "adapters.py", CODE / "scoring_core.py", Path(__file__)))

    def bring_up(self, started):
        if self.action == "up" and self.rec.status_file.exists():
            self.rec.check("no_stack_already_kept", False, reason="a kept stack exists; run --action down first")
            return
        keep = False
        try:
            if not self.build():
                return
            url, headers = self.start_local() if self.target == "local" else self.start_real()
            if url:
                self.operate(url, headers)
            keep = self.action == "up" and url is not None and self.rec.ok()
            if keep:
                self.write_live(started, url)
        except Exception as error:  # record, then always tear down
            self.rec.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:300]}")
        finally:
            if not keep:
                self.take_down()
            shutil.rmtree(self.workdir, ignore_errors=True)

    def build(self):
        result = self.docker("build", "--platform", "linux/amd64", "-f", str(DOCKERFILE), "-t", LOCAL_IMAGE, str(CODE),
                             timeout=900)
        if not self.rec.check("image_built", result.returncode == 0, error=None if result.returncode == 0 else tail(result)):
            return False
        inspect = json.loads(self.docker("image", "inspect", LOCAL_IMAGE).stdout)[0]
        size_mb = round(inspect["Size"] / 1024 / 1024, 1)
        config = inspect["Config"]
        self.rec.facts.update({"image_id": inspect["Id"], "image_size_mb": size_mb})
        self.rec.check("image_under_free_storage", size_mb < IMAGE_LIMIT_MB, size_mb=size_mb, limit_mb=IMAGE_LIMIT_MB)
        return self.rec.check("image_runs_as_non_root", config.get("User") not in (None, "", "root", "0"),
                              user=config.get("User"))

    def start_local(self):
        self.docker("rm", "-f", CONTAINER)
        result = self.docker("run", "-d", "--name", CONTAINER, *serverless_proof.HARDENING,
                             "-p", f"127.0.0.1:{LOCAL_PORT}:8080", LOCAL_IMAGE)
        if not self.rec.check("container_started", result.returncode == 0, error=tail(result) if result.returncode else None):
            return None, None
        url = f"http://127.0.0.1:{LOCAL_PORT}/v1/predict"
        for _ in range(40):
            try:
                http("GET", url, timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        return url, {}

    def start_real(self):
        account = self.g("config", "list", "account", "--format", "value(core.account)")
        if not self.rec.check("gcloud_logged_in", bool(account.stdout.strip()), error=None if account.stdout.strip() else tail(account)):
            return None, None
        state = self.g("projects", "describe", self.project, "--format", "value(lifecycleState)")
        if not self.rec.check("project_active", state.stdout.strip() == "ACTIVE", state=state.stdout.strip() or tail(state)):
            return None, None
        enabled = set(self.g("services", "list", "--enabled", "--project", self.project,
                             "--format", "value(config.name)").stdout.split())
        missing = [api for api in REQUIRED_APIS if api not in enabled]
        if not self.rec.check("required_apis_enabled", not missing, missing=missing,
                              fix="enable them in the console; this proof never enables APIs"):
            return None, None
        created = self.g("artifacts", "repositories", "create", REPOSITORY, "--repository-format", "docker",
                         "--location", REGION, "--project", self.project,
                         "--labels", f"project=cloud360,expires-at={self.rec.expires_at}")
        if not self.rec.check("registry_created", created.returncode == 0, error=tail(created) if created.returncode else None):
            return None, None
        image = image_path(self.project, self.rec.facts["image_id"].split(":")[-1][:12])
        if not self.push(image):
            return None, None
        deployed = self.g(*deploy_command(image, self.project, self.rec.expires_at), timeout=900)
        if not self.rec.check("service_deployed", deployed.returncode == 0, error=tail(deployed) if deployed.returncode else None):
            return None, None
        service = json.loads(deployed.stdout)
        url = service["status"]["url"].rstrip("/") + "/v1/predict"
        self.rec.facts["endpoint_reported"] = "https://cloud360-scoring-<hash>.run.app/v1/predict"
        status, _ = http("POST", url, self.sample, timeout=60)  # no token: must be refused
        self.rec.check("unauthenticated_call_refused", status in (401, 403), status=status)
        token = self.g("auth", "print-identity-token").stdout.strip()
        return url, {"authorization": f"Bearer {token}"}

    def push(self, image):
        config = self.workdir / "docker-config"  # throwaway: the token never reaches the user's docker config
        config.mkdir(parents=True, exist_ok=True)
        (config / "config.json").write_text("{}", encoding="utf-8")
        env = clean_env({"DOCKER_CONFIG": str(config)})
        registry = f"{REGION}-docker.pkg.dev"
        try:
            token = self.g("auth", "print-access-token").stdout.strip()
            login = self.docker("login", "-u", "oauth2accesstoken", "--password-stdin", registry, stdin=token, env=env)
            del token
            if not self.rec.check("registry_login", login.returncode == 0, error=tail(login) if login.returncode else None):
                return False
            self.docker("tag", LOCAL_IMAGE, image)
            pushed = self.docker("push", image, timeout=1200, env=env)
            return self.rec.check("image_pushed", pushed.returncode == 0, error=tail(pushed) if pushed.returncode else None)
        finally:
            self.docker("logout", registry, env=env)
            self.docker("rmi", image)
            shutil.rmtree(config, ignore_errors=True)

    def operate(self, url, headers):
        first = time.perf_counter()
        status, body = http("POST", url, self.sample, headers, timeout=120)
        cold = round(time.perf_counter() - first, 2)
        self.rec.check("api_call_matches_scoring_core", status == 200 and body == self.reference, status=status,
                       first_call_s=cold, body=None if status == 200 else body[:200].decode("utf-8", "replace"))
        status, _ = http("POST", url, b"{not json", headers)
        self.rec.check("api_rejects_malformed_body", status == 400, status=status)
        status, _ = http("GET", url, None, headers)
        self.rec.check("api_rejects_other_methods", status == 405, status=status)
        warm = []
        for _ in range(10):
            started = time.perf_counter()
            http("POST", url, self.sample, headers)
            warm.append(time.perf_counter() - started)
        warm.sort()
        self.rec.facts["latency_ms"] = {"first_call": round(cold * 1000), "warm_median": round(warm[5] * 1000, 1)}

    def write_live(self, started, url):
        teardown = f"py -3.10 -B -m cloud360.gcp_deploy_proof --target {self.target} --action down"
        if self.target == "local":
            self.rec.write_live("Cloud Run (contêiner local, mesma imagem)", "loopback", started, url,
                                [f"docker container {CONTAINER}", f"docker image {LOCAL_IMAGE}"], teardown,
                                self.rec.facts.get("latency_ms"))
        else:
            self.rec.write_live("Cloud Run + Artifact Registry", REGION, started,
                                self.rec.facts["endpoint_reported"],
                                [f"run.googleapis.com/services/{SERVICE}",
                                 f"artifactregistry.googleapis.com/repositories/{REPOSITORY}"],
                                teardown + " --project <project-id> " + FLAG, self.rec.facts.get("latency_ms"),
                                console=f"https://console.cloud.google.com/run?project={self.project}")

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
        else:
            self.g("run", "services", "delete", SERVICE, "--region", REGION, "--project", self.project, timeout=600)
            self.g("artifacts", "repositories", "delete", REPOSITORY, "--location", REGION, "--project", self.project,
                   timeout=600)
            services = self.g("run", "services", "list", "--region", REGION, "--project", self.project,
                              "--format", "value(metadata.name)")
            repos = self.g("artifacts", "repositories", "list", "--location", REGION, "--project", self.project,
                           "--format", "value(name)")
            left = [n for n in services.stdout.split() if n == SERVICE] + [n for n in repos.stdout.split()
                                                                          if n.endswith("/" + REPOSITORY)]
            listed = services.returncode == 0 and repos.returncode == 0
            gone = self.rec.check("gcp_teardown_verified", listed and not left, left=left,
                                  error=None if listed else tail(services if services.returncode else repos))
        if gone:
            self.rec.status_file.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", choices=("local", "gcp"), default="local")
    parser.add_argument("--action", choices=("full", "up", "down"), default="full")
    parser.add_argument("--project", help="the only Google Cloud project this run may touch (gcp target)")
    parser.add_argument(FLAG, dest="authorized", action="store_true")
    args = parser.parse_args(argv)
    if args.target == "gcp":
        if not args.authorized:
            parser.exit(2, f"Nada foi chamado. O deploy no Google Cloud real só roda na sessão conjunta, com {FLAG}.\n")
        if not (args.project and PROJECT_ID.fullmatch(args.project)):
            parser.exit(2, "Informe --project com um ID de projeto válido para o alvo gcp.\n")
    proof = Proof(args.target, args.project, args.action)
    return 0 if proof.execute()["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
