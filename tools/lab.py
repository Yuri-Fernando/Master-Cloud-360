"""Start, stop and inspect Cloud 360 lab profiles (one Compose project, independent profiles).

  py -3.10 -B tools/lab.py plan                 # profiles, images, cache state, memory limits
  py -3.10 -B tools/lab.py up observability     # stage configs, check ports, start one profile
  py -3.10 -B tools/lab.py status
  py -3.10 -B tools/lab.py down observability [--volumes]

Only containers labelled ``cloud360.lab=true`` in the ``cloud360-lab`` project are touched.
"""

import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

COMPOSE = ROOT / "cloud360/labs/compose.yml"
SOURCE = ROOT / "cloud360/labs"
PROJECT = "cloud360-lab"
STATE = ROOT / "_private/cloud360/lab-state"
DEFAULT_LAB_DIR = Path("D:/Claude Temp/staging/cloud360-labs")
PROFILES = ("observability", "data", "dbre", "floci-aws", "floci-aws-lambda", "floci-azure", "floci-gcp", "floci-oci", "loadbalancer", "loadtest",
            "chaos", "k8s")
LOCAL_SOCKETS = {  # the only definition; cloud360.sandbox imports it
    "npipe:////./pipe/dockerDesktopLinuxEngine", "npipe:////./pipe/docker_engine",
    "unix:///var/run/docker.sock", f"unix://{(Path.home() / '.docker/desktop/docker.sock').as_posix()}",
}
SECRET_NAMES = ("CLOUD360_GRAFANA_PASSWORD", "CLOUD360_PG_PASSWORD", "CLOUD360_BI_READER_PASSWORD")


def lab_dir():
    path = Path(os.environ.get("CLOUD360_LAB_DIR", DEFAULT_LAB_DIR)).resolve()
    if path.drive.upper() == "G:" or ROOT in path.parents or path == ROOT:
        raise ValueError("lab staging must live outside the synced G: drive and the repository")
    return path


def lab_secrets():
    """Random per-installation lab passwords, kept only in the ignored private area."""
    path = STATE / "secrets.json"
    if path.exists():
        values = json.loads(path.read_text(encoding="utf-8"))
    else:
        values = {}
    changed = False
    for name in SECRET_NAMES:
        if not values.get(name):
            values[name] = secrets.token_urlsafe(18)
            changed = True
    if changed:
        STATE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values, indent=2), encoding="utf-8")
    return values


def environment():
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("COMPOSE_", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS",
                                         "DOCKER_CERT_PATH", "AWS_", "AZURE_", "GOOGLE_", "OCI_"))}
    env.update(lab_secrets())
    env["CLOUD360_LAB_DIR"] = lab_dir().as_posix()
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"
    return env


def docker(*args, timeout=240, check=True):
    result = subprocess.run(["docker", *args], cwd=ROOT, env=environment(), capture_output=True,
                            encoding="utf-8", errors="replace", timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"docker {' '.join(args[:3])} exited {result.returncode}: {result.stderr.strip()[-600:]}")
    return result.stdout.strip()


def require_local_docker():
    context = docker("context", "show", timeout=20)
    endpoint = docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}", timeout=20)
    if endpoint not in LOCAL_SOCKETS:
        raise ValueError("labs require a local Docker engine")
    return context


# Proofs share one Compose project, its networks and loopback ports: two at once collided (sweep 82dbab0209bd).
# Any command that changes the project takes an exclusive lock for the life of the process; the OS releases it when
# the process ends, even on a crash. A runner that holds it (tools.reproof_all) passes it to its child proofs.
LOCK = STATE / "lab.lock"
LOCK_ENV = "CLOUD360_LAB_LOCK_HELD"
MUTATING = {"up", "run", "create", "start", "restart", "rm", "down", "stop", "kill", "pause", "unpause"}
_lock_handle = None


class LabBusy(RuntimeError):
    pass


def _try_lock(handle):
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def acquire_lab(owner):
    """Exclusive lock on the lab project for this process and its children; raises LabBusy naming the holder."""
    global _lock_handle
    if _lock_handle is not None or os.environ.get(LOCK_ENV) == "1":
        return
    STATE.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK, "a+b")
    try:
        _try_lock(handle)
    except OSError:
        handle.close()
        holder = LOCK.with_suffix(".owner")
        who = holder.read_text(encoding="utf-8") if holder.exists() else "unknown"
        raise LabBusy(f"the lab is in use by another proof ({who}); proofs run one at a time") from None
    _lock_handle = handle
    LOCK.with_suffix(".owner").write_text(json.dumps({"pid": os.getpid(), "owner": owner}), encoding="utf-8")
    os.environ[LOCK_ENV] = "1"  # inherited by child processes started from here


def compose(*args, profiles=(), timeout=600):
    if args and args[0] in MUTATING:
        acquire_lab(Path(sys.argv[0]).stem or "lab")
    flags = [item for profile in profiles for item in ("--profile", profile)]
    return docker("compose", "-f", str(COMPOSE), "-p", PROJECT, *flags, *args, timeout=timeout)


def config(profiles=PROFILES):
    return json.loads(compose("config", "--format", "json", profiles=profiles, timeout=60))


def stage():
    target = lab_dir()
    for name in ("observability", "loadtest", "dbre", "loadbalancer", "chaos"):
        destination = target / name
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(SOURCE / name, destination)
    (target / "logs").mkdir(parents=True, exist_ok=True)
    return target


def published(service):
    ports = []
    for port in service.get("ports", []):
        host_ip, host_port = port.get("host_ip"), port.get("published")
        if host_ip != "127.0.0.1":
            raise ValueError(f"lab port must bind 127.0.0.1, got {host_ip!r}")
        ports.append(int(host_port))
    return ports


def port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def services_for(profiles):
    return {name: service for name, service in config(profiles)["services"].items()
            if set(service.get("profiles", [])) & set(profiles)}


def image_cache():
    rows = docker("images", "--format", "{{.Repository}}:{{.Tag}}\t{{.Size}}", timeout=60).splitlines()
    return dict(row.split("\t", 1) for row in rows if "\t" in row)


def plan():
    cache = image_cache()
    result = {}
    for profile in PROFILES:
        services = services_for((profile,))
        result[profile] = {
            "services": sorted(services),
            "images": {service["image"]: cache.get(service["image"], "NOT_CACHED") for service in services.values()},
            "mem_limit_mib": sum(int(service.get("mem_limit", 0)) // (1024 * 1024) for service in services.values()),
            "ports": sorted(port for service in services.values() for port in published(service)),
        }
    return result


def up(profiles, wait=True):
    require_local_docker()
    stage()
    services = services_for(profiles)
    running = {row["service"] for row in status() if row["state"] == "running"}
    busy = [port for name, service in services.items() if name not in running
            for port in published(service) if not port_free(port)]
    if busy:
        raise RuntimeError(f"host ports already in use: {sorted(busy)}")
    args = ["up", "-d", "--remove-orphans"] + (["--wait", "--wait-timeout", "180"] if wait else [])
    compose(*args, profiles=profiles)
    return status()


def down(profiles, volumes=False):
    require_local_docker()
    services = sorted(services_for(profiles))
    if services:
        compose("rm", "--stop", "--force", *(["-v"] if volumes else []), *services, profiles=profiles)
    if volumes:
        for row in docker("volume", "ls", "--filter", f"label=com.docker.compose.project={PROJECT}",
                          "--format", "{{.Name}}", timeout=60).splitlines():
            if any(row.endswith(f"_{suffix}") for suffix in ("prometheus_data", "loki_data", "postgres_data")):
                docker("volume", "rm", row, timeout=60, check=False)
    remaining = status()
    if not remaining:
        docker("network", "rm", f"{PROJECT}_default", timeout=60, check=False)
    return remaining


def status():
    rows = docker("ps", "-a", "--filter", f"label=com.docker.compose.project={PROJECT}",
                  "--filter", "label=cloud360.lab=true", "--format", "{{json .}}", timeout=60).splitlines()
    result = []
    for row in map(json.loads, rows):
        labels = dict(item.split("=", 1) for item in row["Labels"].split(",") if "=" in item)
        result.append({"name": row["Names"], "service": labels.get("com.docker.compose.service"),
                       "state": row["State"], "status": row["Status"], "ports": row["Ports"]})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("plan", "stage", "up", "down", "status"))
    parser.add_argument("profiles", nargs="*", help=f"one or more of {', '.join(PROFILES)}")
    parser.add_argument("--volumes", action="store_true", help="with down: remove this project's lab volumes")
    parser.add_argument("--no-wait", action="store_true")
    args = parser.parse_args()
    unknown = set(args.profiles) - set(PROFILES)
    if unknown:
        parser.error(f"unknown profiles: {sorted(unknown)}")
    if args.command in ("up", "down") and not args.profiles:
        parser.error("name at least one profile")
    try:
        if args.command == "plan":
            output = plan()
        elif args.command == "stage":
            output = {"staged": stage().as_posix()}
        elif args.command == "up":
            output = up(args.profiles, wait=not args.no_wait)
        elif args.command == "down":
            output = {"remaining": down(args.profiles, args.volumes)}
        else:
            output = status()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"lab {args.command} failed: {error}\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
