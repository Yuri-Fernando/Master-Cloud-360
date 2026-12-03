"""Run Floci storage probes and GCP Pub/Sub with run-owned Docker resources and JSON evidence."""

import argparse
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
from time import monotonic, sleep
from uuid import uuid4

from cloud360.gcp_pubsub import MESSAGE_HASH, run_pubsub
from cloud360.inventory import InventoryRun
from cloud360.storage import PAYLOAD_HASH, run_storage

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "cloud360/compose/storage.yml"
PROVIDERS = {
    "aws": ("floci-aws", 4566, "floci/floci:2.4.0", ("boto3", "botocore")),
    "azure": ("floci-azure", 4577, "floci/floci-az:0.17.0", ("azure-storage-blob", "azure-core", "requests")),
    "gcp": ("floci-gcp", 4588, "floci/floci-gcp:0.13.0",
            ("google-cloud-storage", "google-cloud-pubsub", "google-auth", "grpcio", "requests")),
    "oci": ("floci-oci", 4599, "floci/floci-oci:0.8.0", ("requests",)),
}
LOCAL_SOCKETS = {
    "npipe:////./pipe/dockerDesktopLinuxEngine", "npipe:////./pipe/docker_engine",
    "unix:///var/run/docker.sock", f"unix://{(Path.home() / '.docker/desktop/docker.sock').as_posix()}",
}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def docker_client(context):
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("COMPOSE_", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_API_VERSION",
                                         "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "DOCKER_DEFAULT_PLATFORM"))}
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"

    def docker(*args, timeout=30):
        result = subprocess.run(
            ["docker", "--context", context, *args], cwd=ROOT, env=env,
            capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
        if result.returncode:
            raise RuntimeError(f"Docker {args[0]} exited {result.returncode}: {result.stderr.strip()[:500]}")
        return result.stdout.strip()

    endpoint = docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}")
    if endpoint not in LOCAL_SOCKETS:
        raise ValueError("this lab requires a local Docker socket")
    return docker


def published_port(binding):
    host, separator, port = binding.rpartition(":")
    if host != "127.0.0.1" or not separator or not port.isascii() or not port.isdecimal():
        raise ValueError(f"sandbox port must be bound to IPv4 loopback, got {binding!r}")
    if not 0 < int(port) <= 65535:
        raise ValueError("invalid published port")
    return int(port)


def wait_ready(port, timeout=75, path="/_floci/health"):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        conn = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("GET", path)
            if conn.getresponse().status == 200:
                return
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        sleep(1)
    raise TimeoutError("emulator health endpoint did not return HTTP 200")


def run_provider(provider, context, pull, inventory_enabled=False, activity_enabled=False):
    service, container_port, image, packages = PROVIDERS[provider]
    stage = "pr04" if inventory_enabled else ("pr03" if provider == "gcp" else "pr02")
    if activity_enabled:
        stage = "pr06"
        packages += ("pandas", "pyarrow", "jsonschema")
    project = f"cloud360-{stage}-{provider}-{uuid4().hex[:12]}"
    report = {
        "schema_version": 1, "provider": provider, "run_id": project, "started_utc": utc(),
        "image": image, "fixture_sha256": PAYLOAD_HASH, "real_cloud_spend_brl": 0, "checks": [],
    }
    inventory = None
    if inventory_enabled:
        inventory = InventoryRun(provider, project, report.setdefault("inventory", {}))
    if activity_enabled:
        del report["fixture_sha256"]
    elif provider == "gcp":
        report["pubsub_fixture_sha256"] = MESSAGE_HASH
    phase = "preflight"

    def check(name, action):
        start = monotonic()
        result = {"name": name, "status": "PASS"}
        try:
            return action()
        except Exception as error:
            result.update(status="FAIL", error_type=type(error).__name__, message=str(error)[:500])
            raise
        finally:
            result["duration_ms"] = round((monotonic() - start) * 1000)
            report["checks"].append(result)

    try:
        report["source_commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=20).strip()
        docker = check("docker_context_is_local", lambda: docker_client(context))
        engine = check("docker_engine", lambda: docker("version", "--format", "{{.Server.Os}} {{.Server.Version}}", timeout=60))
        if not engine.startswith("linux "):
            raise ValueError("this lab requires a Linux container engine")
        report["engine"] = engine
        report["sdk_versions"] = check("sdk_versions", lambda: {name: version(name) for name in packages})
        if pull:
            check("pull_pinned_public_image", lambda: docker("pull", image, timeout=360))
        report["image_digests"] = check("image_digest", lambda: json.loads(
            docker("image", "inspect", image, "--format", "{{json .RepoDigests}}")))
        if not report["image_digests"]:
            raise ValueError("tag has no registry digest")
        report["image_id"] = docker("image", "inspect", image, "--format", "{{.Id}}")

        def compose(*args):
            return docker("compose", "--project-name", project, "--file", str(COMPOSE),
                          "--profile", provider, *args, timeout=90)

        def verify_teardown():
            label = f"label=com.docker.compose.project={project}"
            for command in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q")):
                if docker(*command, "--filter", label):
                    raise RuntimeError("Compose project still owns Docker resources")

        phase = "sandbox"
        try:
            check("compose_up", lambda: compose("up", "--detach", "--pull", "never", service))
            port = check("loopback_binding", lambda: published_port(compose("port", service, str(container_port))))
            health_path = "/_floci-gcp/health" if provider == "gcp" else "/_floci/health"
            report["health_path"] = health_path
            check("emulator_health", lambda: wait_ready(port, path=health_path))
            if activity_enabled:
                from cloud360.customer_activity import run_customer_activity

                output = ROOT / "_private/cloud360/evidence" / stage / project
                report["activity"] = check("customer_activity_workflow",
                                           lambda: run_customer_activity(port, check, output))
            else:
                try:
                    check("storage_workflow", lambda: run_storage(provider, port, check, inventory))
                finally:
                    if provider == "gcp":
                        check("pubsub_workflow", lambda: run_pubsub(port, check, inventory))
                    if provider == "oci":
                        from cloud360.oci_queue import run_queue

                        check("queue_workflow", lambda: run_queue(port, check))
        finally:
            try:
                check("compose_down", lambda: compose("down", "--volumes", "--remove-orphans"))
            finally:
                check("verify_docker_teardown", verify_teardown)
    except Exception as error:
        report.update(status="BLOCKED" if phase == "preflight" else "FAILED",
                      error_type=type(error).__name__, error=str(error)[:500])
    else:
        report["status"] = "DATA_PLANE_VERIFIED_LOCAL"

    report["finished_utc"] = utc()
    target = ROOT / "_private/cloud360/evidence" / stage / f"{project}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(f"{provider}: {report['status']} | {target.relative_to(ROOT).as_posix()}", flush=True)
    return report["status"] == "DATA_PLANE_VERIFIED_LOCAL"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["aws", "azure", "gcp", "oci", "both"], default="both")
    parser.add_argument("--docker-context", default="desktop-linux" if os.name == "nt" else "default")
    parser.add_argument("--pull", action="store_true", help="fetch only the pinned public emulator images")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inventory", action="store_true", help="record read-only observations of this run")
    mode.add_argument("--customer-activity", action="store_true", help="run the local RetentIQ to Argus activity lab")
    args = parser.parse_args()
    if args.customer_activity and args.provider != "gcp":
        parser.error("--customer-activity requires --provider gcp")
    for key in tuple(os.environ):
        if key.upper().startswith("AWS_") or key.upper() in {"STORAGE_EMULATOR_HOST", "PUBSUB_EMULATOR_HOST"}:
            del os.environ[key]
    os.environ.update(AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull,
                      AWS_EC2_METADATA_DISABLED="true")
    providers = ("aws", "azure") if args.provider == "both" else (args.provider,)
    results = [run_provider(provider, args.docker_context, args.pull, args.inventory, args.customer_activity) for provider in providers]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
