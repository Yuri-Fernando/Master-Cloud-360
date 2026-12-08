"""Restore test of the Oracle showcase backup in isolation, on the owner's machine (REAUDITORIA §8.2).

  py -3.10 -B -m tools.oracle_restore [--archive <file>]

Never touches the VPS. Takes the newest archive written by ``tools.oracle_showcase backup`` (or ``--archive``),
checks its SHA-256 sidecar, extracts it to a fresh staging folder refusing absolute paths, ``..``, links and devices,
checks every bundle file against MANIFEST.json, reads only the variable NAMES of ``.env`` (never values), validates
the compose file, rebuilds the image from the bundle, runs it with the same hardening as the VPS (read-only, no
capabilities, no-new-privileges, non-root, memory/CPU/PID limits) on an ephemeral loopback port, checks that it
serves the snapshot and refuses writes, validates the Prometheus rules with promtool (no network) and the Grafana
dashboard JSON, then removes only the container and image tag it created. Answers whether the showcase can be
rebuilt elsewhere from the backup alone, without the Oracle Always Free VPS.
Evidence: _private/cloud360/evidence/oracle_restore/<run_id>.json (no paths of the owner's machine, no values).
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from uuid import uuid4

from cloud360 import showcase

ROOT = showcase.ROOT
CONFIG = ROOT / "_private/cloud360/oracle.json"
EVIDENCE = ROOT / "_private/cloud360/evidence/oracle_restore"
STAGING = Path(os.getenv("CLOUD360_STAGING", "D:/Claude Temp/staging")) / "cloud360-restore"
PROMETHEUS = "prom/prometheus:v3.5.5"  # same pin as cloud360/labs/compose.yml
HOST = "127.0.0.1:8765"  # Host header the image accepts (CLOUD360_ALLOWED_HOSTS below)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def newest_archive():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    folder = Path(cfg.get("backup_dir") or ROOT.parents[1] / "Backups/cloud360-oracle")
    archives = sorted(folder.glob("cloud360-oracle-*.tar.gz"))
    if not archives:
        raise SystemExit("no backup archive found; run tools.oracle_showcase backup first")
    return archives[-1], len(archives)


def unsafe_members(tar):
    """Names that must never be extracted: absolute, parent traversal, links, devices, FIFOs."""
    bad = []
    for member in tar.getmembers():
        path = PurePosixPath(member.name)
        if path.is_absolute() or ".." in path.parts or not (member.isfile() or member.isdir()):
            bad.append(member.name)
    return bad


def env_names(text):
    """Variable names of a dotenv text; values are dropped on read and never returned."""
    names = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            names.append(line.split("=", 1)[0].removeprefix("export ").strip())
    return sorted(names)


def manifest_mismatches(bundle):
    data = json.loads((bundle / "MANIFEST.json").read_text(encoding="utf-8"))
    bad = [name for name, digest in data["files"].items()
           if not (bundle / name).is_file() or sha256((bundle / name).read_bytes()).hexdigest() != digest]
    return data, bad


class Restore:
    def __init__(self):
        self.run_id = f"cloud360-oracle-restore-{uuid4().hex[:12]}"
        self.record = {"run_id": self.run_id, "started_utc": utc(), "checks": [], "facts": {},
                       "real_cloud_spend_brl": 0, "touches_vps": False}
        self.tag = f"cloud360-restore-test:{self.run_id[-12:]}"
        self.container = self.run_id

    def check(self, name, ok, detail=""):
        self.record["checks"].append({"name": name, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:300]})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {str(detail)[:120]}", flush=True)
        return ok

    @staticmethod
    def sh(args, timeout=600, **kw):
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, **kw)

    def run(self, archive=None):
        if archive:
            archive, count = Path(archive), 1
        else:
            archive, count = newest_archive()
        self.record["facts"].update(archive=archive.name, archives_available=count)
        data = archive.read_bytes()
        sidecar = archive.with_name(archive.name + ".sha256")
        expected = sidecar.read_text(encoding="utf-8").split()[0] if sidecar.exists() else ""
        if not self.check("archive_hash_matches_sidecar", sha256(data).hexdigest() == expected, expected[:16]):
            return self.finish()

        target = STAGING / self.run_id
        target.mkdir(parents=True)
        try:
            self.restore(archive, target)
        finally:  # the extraction holds a copy of the VPS .env: never leave it behind
            shutil.rmtree(target, ignore_errors=True)
        self.check("staging_extraction_removed", not target.exists())
        return self.finish()

    def restore(self, archive, target):
        with tarfile.open(archive) as tar:
            bad = unsafe_members(tar)
            if not self.check("archive_members_safe", not bad, bad[:5] or f"{len(tar.getmembers())} entries"):
                return
            tar.extractall(target)
        app = target / "cloud360"
        bundle = app / "bundle"

        manifest, bad = manifest_mismatches(bundle)
        self.check("bundle_files_match_manifest", not bad, bad[:5] or f"{len(manifest['files'])} files")
        self.record["facts"]["bundle_git_sha"] = manifest.get("git_sha")
        snapshot = json.loads((bundle / "snapshot/snapshot.json").read_text(encoding="utf-8"))
        self.check("snapshot_has_no_leak", not showcase.leaks(json.dumps(snapshot, ensure_ascii=False)))

        env = app / ".env"
        names = env_names(env.read_text(encoding="utf-8")) if env.exists() else []
        example = env_names((app / ".env.example").read_text(encoding="utf-8"))
        self.check("env_names_are_the_documented_ones", bool(names) and set(names) <= set(example),
                   f"names {names} (values not read into evidence)")
        self.record["facts"]["env_names"] = names

        config = self.sh(["docker", "compose", "-f", str(app / "compose.yaml"), "--env-file", str(env),
                          "config", "--quiet"], 120)
        self.check("compose_config_valid", config.returncode == 0, config.stderr[-200:])

        built = self.sh(["docker", "build", "-q", "-t", self.tag, str(bundle)], 900)
        if not self.check("image_rebuilt_from_backup", built.returncode == 0, built.stderr[-200:] or self.tag):
            return
        try:
            self.serve()
        finally:
            self.sh(["docker", "rm", "-f", self.container], 120)
            self.sh(["docker", "image", "rm", self.tag], 120)
            left = self.sh(["docker", "ps", "-a", "-q", "--filter", f"name={self.container}"], 60).stdout.strip()
            gone = self.sh(["docker", "image", "inspect", self.tag], 60).returncode != 0
            self.check("teardown_removed_only_own_container_and_tag", not left and gone)

        rules = self.sh(["docker", "run", "--rm", "--network", "none", "-v", f"{(app / 'observability').as_posix()}:/r:ro",
                         "--entrypoint", "promtool", PROMETHEUS, "check", "rules", "/r/cloud360-rules.yml"], 180)
        self.check("prometheus_rules_valid", rules.returncode == 0, (rules.stdout + rules.stderr)[-160:])
        try:
            panels = json.loads((app / "observability/cloud360-showcase.json").read_text(encoding="utf-8"))
            self.check("grafana_dashboard_json_valid", bool(panels.get("panels")), f"{len(panels.get('panels', []))} panels")
        except ValueError as error:
            self.check("grafana_dashboard_json_valid", False, error)
        return

    def serve(self):
        started = self.sh(["docker", "run", "-d", "--name", self.container, "--read-only", "--user", "65534:65534",
                           "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                           "--tmpfs", "/run/cloud360:size=1m,mode=1777", "--tmpfs", "/tmp:size=4m,mode=1777",
                           "--memory", "256m", "--cpus", "0.5", "--pids-limit", "64", "-p", "127.0.0.1::8765",
                           "-e", f"CLOUD360_ALLOWED_HOSTS={HOST}", "-e", "CLOUD360_PUBLIC_URL=http://127.0.0.1/",
                           self.tag], 120)
        if not self.check("container_started_hardened", started.returncode == 0, started.stderr[-200:]):
            return
        port = self.sh(["docker", "port", self.container, "8765/tcp"], 60).stdout.strip().rsplit(":", 1)[-1]
        base = f"http://127.0.0.1:{port}"
        status, body, deadline = None, b"", time.monotonic() + 60
        while time.monotonic() < deadline and status != 200:
            status, body = self.fetch(base + "/api/v1/overview")
            if status != 200:
                time.sleep(1)
        overview = json.loads(body) if status == 200 else {}
        self.check("restored_app_serves_snapshot", status == 200 and bool(overview), f"HTTP {status}")
        page, _ = self.fetch(base + "/")
        self.check("restored_app_serves_page", page == 200, f"HTTP {page}")
        write, _ = self.fetch(base + "/api/v1/overview", method="POST")
        self.check("restored_app_refuses_writes", write in (403, 405), f"HTTP {write}")
        user = self.sh(["docker", "inspect", self.container, "--format",
                        "{{.Config.User}}|{{.HostConfig.ReadonlyRootfs}}|{{.HostConfig.CapDrop}}"], 60).stdout.strip()
        self.check("runtime_hardening_applied", user.startswith("65534:65534|true|") and "ALL" in user, user)

    @staticmethod
    def fetch(url, method="GET"):
        request = urllib.request.Request(url, method=method, headers={"Host": HOST},
                                         data=b"{}" if method == "POST" else None)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, b""
        except (urllib.error.URLError, OSError):
            return None, b""

    def finish(self):
        checks = self.record["checks"]
        self.record.update(finished_utc=utc(), status="PASS" if checks and all(c["status"] == "PASS" for c in checks)
                           else "FAIL", passed=sum(c["status"] == "PASS" for c in checks), total=len(checks))
        text = json.dumps(self.record, indent=2, ensure_ascii=False, sort_keys=True)
        found = showcase.leaks(text)
        if found:
            raise SystemExit(f"evidence refused, sensitive content: {found}")
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_text(text, encoding="utf-8")
        raw = path.read_bytes()
        print(json.dumps({"run_id": self.run_id, "status": self.record["status"], "passed": self.record["passed"],
                          "total": self.record["total"], "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(raw).hexdigest()}, indent=1))
        return self.record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--archive", help="a specific backup archive (default: the newest one)")
    args = parser.parse_args(argv)
    return 0 if Restore().run(args.archive)["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
