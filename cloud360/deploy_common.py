"""Shared pieces of the GCP and Azure deploy proofs: checks, evidence, live status and safe subprocesses.

The AWS proof (aws_deploy_proof.py) predates this module and keeps its own copy of the same contract.
Live status files follow the contract that cloud360/clouds.py validates for the dashboard.
"""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / "_private/cloud360/live"
STAGING = Path(os.getenv("CLOUD360_STAGING", "D:/Claude Temp/staging")) / "cloud360-deploy"
SECRET_ENV = ("AWS_", "TF_VAR_", "ARM_", "AZURE_CLIENT_SECRET", "AZURE_CLIENT_CERTIFICATE", "AZURE_PASSWORD",
              "AZURE_USERNAME", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CREDENTIALS", "CLOUDSDK_AUTH_ACCESS_TOKEN",
              "CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def tomorrow():
    return (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")


def clean_env(extra=None):
    """Subprocess environment without injected cloud credentials: only the owner's interactive CLI login is used."""
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith(SECRET_ENV)}
    env.update(extra or {})
    return env


def scrub(text):
    """Remove e-mail addresses from text kept in evidence."""
    return EMAIL.sub("<email>", text or "")


def tail(result, size=300):
    return scrub(((result.stderr or "") + " " + (result.stdout or "")).strip().replace("\n", " "))[-size:]


def http(method, url, body=None, headers=None, timeout=30):
    request = Request(url, data=body, method=method, headers={"content-type": "application/json", **(headers or {})})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


class Recorder:
    """Checks, facts and the evidence record, with the same shape as the AWS deploy proof."""

    def __init__(self, provider, target, action, evidence_dir, scope):
        from uuid import uuid4

        self.provider, self.target, self.action = provider, target, action
        self.run_id = f"cloud360-deploy-{provider}-{target}-{action}-{uuid4().hex[:12]}"
        self.evidence_dir, self.scope = evidence_dir, scope
        self.checks, self.facts = [], {"target": target}
        self.status_file = LIVE / f"{provider}-{target}.json"
        self.expires_at = tomorrow()

    def check(self, name, ok, **detail):
        status = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        self.checks.append({**detail, "name": name, "status": status})
        print(f"[{status}] {name} {json.dumps(detail, ensure_ascii=False, default=str)[:260]}", flush=True)
        return status == "PASS"

    def ok(self):
        return bool(self.checks) and all(c["status"] in ("PASS", "SKIP") for c in self.checks)

    def write_live(self, service, region, started, endpoint, resources, teardown, latency_ms=None, **extra):
        LIVE.mkdir(parents=True, exist_ok=True)
        status = {"provider": self.provider, "target": self.target, "service": service, "region": region,
                  "status": "running", "since_utc": started, "expires_at": self.expires_at, "run_id": self.run_id,
                  "endpoint": endpoint, "resources": resources, "latency_ms": latency_ms, "teardown": teardown, **extra}
        self.status_file.write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
        self.check("live_status_written", True, file=self.status_file.relative_to(ROOT).as_posix())

    def finish(self, started, spend, kit_files=()):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.ok() else "FAIL"
        record = {"run_id": self.run_id, "status": status, "provider": self.provider, "target": self.target,
                  "action": self.action, "started_utc": started, "finished_utc": utc(), "source_commit": commit,
                  "worktree_dirty": dirty, "real_cloud_spend_brl": spend, "scope": self.scope,
                  "kit_sha256": {Path(p).relative_to(ROOT).as_posix(): sha256(Path(p).read_bytes()).hexdigest()
                                 for p in kit_files},
                  "checks": self.checks, "facts": self.facts}
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False, default=str).encode()
        path = self.evidence_dir / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(),
                          "passed": sum(c["status"] == "PASS" for c in self.checks), "total": len(self.checks)},
                         indent=1))
        return record
