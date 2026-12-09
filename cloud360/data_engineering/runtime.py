"""Run lab Spark jobs in an isolated container and Argus code at its pin, from the Master Cloud 360.

- Image ``cloud360-de-lab:3.5`` (thin layer over Argus' ``argus-spark-delta:3.5``).
- ``--network none``, CPU/memory caps, no Docker socket, no privileged flags, ``--rm``.
- Work directory under ``D:/Claude Temp/staging/de-lab/<run>`` (never the Drive); job code copied there.
- One lab run at a time (lock file); preflight checks free RAM/disk before starting.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
JOBS = Path(__file__).with_name("jobs")
IMAGE = "cloud360-de-lab:3.5"
STAGING = Path(os.environ.get("CLOUD360_DE_STAGING", "D:/Claude Temp/staging/de-lab"))


class LabBusy(RuntimeError):
    pass


def preflight(min_free_gb_disk: float = 10.0) -> dict:
    """Facts about the host and Docker VM before running anything heavy."""
    out = {"disk_free_gb": round(shutil.disk_usage(STAGING.anchor or "D:/").free / 2**30, 1)}
    info = subprocess.run(["docker", "info", "--format", "{{.NCPU}} {{.MemTotal}}"], capture_output=True, text=True, timeout=60)
    if info.returncode == 0 and info.stdout.split():
        cpus, mem = info.stdout.split()
        out.update(docker_cpus=int(cpus), docker_mem_gb=round(int(mem) / 2**30, 1))
    image = subprocess.run(["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"], capture_output=True, text=True, timeout=60)
    out["image_id"] = image.stdout.strip() if image.returncode == 0 else None
    out["ok"] = bool(out["image_id"]) and out["disk_free_gb"] >= min_free_gb_disk and out.get("docker_cpus", 0) >= 2
    return out


@contextmanager
def lab_lock():
    STAGING.mkdir(parents=True, exist_ok=True)
    lock = STAGING / "LAB.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        age = time.time() - lock.stat().st_mtime
        raise LabBusy(f"another data engineering lab run holds the lock ({age:.0f}s old)")
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)


def workspace(run_id: str) -> Path:
    work = STAGING / run_id
    (work / "jobs").mkdir(parents=True, exist_ok=True)
    for path in JOBS.glob("*.py"):
        shutil.copyfile(path, work / "jobs" / path.name)
    return work


def export_pin(repo_id: str, paths: list[str], dest: Path) -> dict:
    """``git archive`` of selected paths of an owner repository at its verified pin (read-only snapshot)."""
    from tools import repo_pins

    manifest = json.loads((ROOT / "ecosystem/repos.json").read_text(encoding="utf-8"))
    entry = manifest["repos"][repo_id]
    folder, pin = repo_pins.resolve(entry), entry["ref"]
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "-C", str(folder), "archive", "--format=tar", pin, *paths], capture_output=True, timeout=120)
    if archive.returncode != 0:
        raise RuntimeError(f"{repo_id}: git archive failed at {pin[:12]}: {archive.stderr.decode()[:200]}")
    tar = dest / f"{repo_id}.tar"
    tar.write_bytes(archive.stdout)
    shutil.unpack_archive(tar, dest, "tar")
    tar.unlink()
    return {"repo": repo_id, "pin": pin, "paths": paths}


VOLUME_PREFIX = "cloud360-de-lab-"


def data_volume(name: str) -> str:
    """Named Docker volume (VM-native disk) for heavy lake data; labelled so teardown finds only ours."""
    vol = VOLUME_PREFIX + name
    subprocess.run(["docker", "volume", "create", "--label", "project=cloud360-de-lab", vol], capture_output=True, check=True, timeout=60)
    return vol


def remove_volumes() -> list[str]:
    """Remove only this lab's volumes (label filter + name prefix); never touches other projects."""
    listed = subprocess.run(["docker", "volume", "ls", "-q", "--filter", "label=project=cloud360-de-lab"], capture_output=True, text=True, timeout=60)
    names = [n for n in listed.stdout.split() if n.startswith(VOLUME_PREFIX)]
    for name in names:
        subprocess.run(["docker", "volume", "rm", name], capture_output=True, timeout=120)
    return names


def run_job(work: Path, job: str, args: list[str] | None = None, cpus: int = 4, memory: str = "9g",
            timeout: int = 3600, env: dict | None = None, volume: str | None = None) -> dict:
    """Run ``jobs/<job>.py`` in the container; the job writes /work/out/<job>.json. Returns it plus run facts.

    ``volume``: a named volume (see ``data_volume``) mounted at /data and exported to jobs as LAB_DATA."""
    (work / "out").mkdir(exist_ok=True)
    env = dict(env or {})
    if volume:
        env["LAB_DATA"] = "/data"
    result_path = work / "out" / f"{job}.json"
    result_path.unlink(missing_ok=True)
    # --hostname localhost: with --network none the JVM cannot resolve the random container hostname.
    cmd = ["docker", "run", "--rm", "--network", "none", "--hostname", "localhost", "--cpus", str(cpus), "--memory", memory,
           "-e", "SPARK_LOCAL_IP=127.0.0.1", "-e", "PYARROW_IGNORE_TIMEZONE=1",
           "--security-opt", "no-new-privileges", "-e", "PYTHONHASHSEED=0", "-e", f"LAB_CORES={cpus}"]
    for key, value in env.items():
        cmd += ["-e", f"{key}={value}"]
    if volume:
        cmd += ["-v", f"{volume}:/data"]
    cmd += ["-v", f"{work.as_posix()}:/work", "-w", "/work", IMAGE, "python3", f"/work/jobs/{job}.py",
            "--out", f"/work/out/{job}.json", *(args or [])]
    started = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    elapsed = round(time.perf_counter() - started, 2)
    payload = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
    tail = [line for line in proc.stderr.splitlines() if "WARN" not in line][-15:]
    return {"job": job, "exit_code": proc.returncode, "container_wall_s": elapsed, "result": payload,
            "stderr_tail": tail if proc.returncode else [],
            "isolation": {"network": "none", "cpus": cpus, "memory": memory, "docker_socket": False, "privileged": False,
                          "data": "named volume (VM disk)" if volume else "bind mount (Windows D:)"}}
