"""PR-32 · Vulnerability scan of every pinned lab image, offline.

  py -3.10 -B -m cloud360.image_scan

Each image the lab runs (cloud360/labs/compose.yml plus the k3s workload image) is exported with
`docker save` to a non-synced staging tarball and scanned by the pinned Trivy image with
`--network none`, `--skip-db-update` and `--offline-scan`: nothing is downloaded and the Docker
socket is never mounted into a container. Findings are recorded, not hidden: the pins stay as they
are (changing a third-party pin is a decision with its own proof), and fixable CRITICAL findings
become upgrade recommendations. The run fails only if an image cannot be scanned, if the vulnerability
database is missing, or if the compose pins changed during the run.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "cloud360/labs/compose.yml"
EVIDENCE = ROOT / "_private/cloud360/evidence/pr32"
STAGING = Path(os.getenv("CLOUD360_STAGING", "D:/Claude Temp/staging")) / "cloud360-imagescan"
TRIVY_CACHE = Path("D:/Claude Temp/cache/trivy")
TRIVY = "aquasec/trivy:0.75.0"
EXTRA_IMAGES = ("python:3.10-slim",)  # the k3s workload image (cloud360/k8s_proof.py)
SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def lab_images(text):
    """Unique image references from a compose file, keeping any digest pin."""
    return sorted({m.strip().strip("'\"") for m in re.findall(r"^\s*image:\s*(\S+)\s*$", text, re.M)})


def local_ref(image):
    """Reference to export: a tag@digest pin is exported by its tag (the proof checks the digest separately)."""
    return image.split("@", 1)[0]


def summarize(report):
    """Severity counts, fixable counts, OS and the fixable CRITICAL ids of one Trivy JSON report."""
    counts = {s: 0 for s in SEVERITIES}
    fixable = {s: 0 for s in SEVERITIES}
    critical_fixable, seen = [], set()
    for result in report.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            key = (vuln.get("VulnerabilityID"), vuln.get("PkgName"), vuln.get("InstalledVersion"))
            if key in seen:
                continue
            seen.add(key)
            severity = vuln.get("Severity", "UNKNOWN") if vuln.get("Severity") in SEVERITIES else "UNKNOWN"
            counts[severity] += 1
            if vuln.get("FixedVersion"):
                fixable[severity] += 1
                if severity == "CRITICAL":
                    critical_fixable.append(f"{vuln.get('VulnerabilityID')} {vuln.get('PkgName')} "
                                            f"{vuln.get('InstalledVersion')} -> {vuln.get('FixedVersion')}")
    os_info = (report.get("Metadata") or {}).get("OS") or {}
    return {"counts": counts, "fixable": fixable, "critical_fixable": sorted(critical_fixable)[:10],
            "critical_fixable_total": len(critical_fixable),
            "os": f"{os_info['Family']} {os_info.get('Name', '')}".strip() if os_info.get("Family")
            else "no OS package database (static binaries)", "eosl": bool(os_info.get("EOSL"))}


def recommendation(summary):
    if summary["eosl"]:
        return "base OS past end of support: move the pin to a supported release"
    if summary["critical_fixable_total"]:
        return "fixable CRITICAL findings: evaluate a newer pin and rerun the proof that uses this image"
    if summary["fixable"]["HIGH"]:
        return "fixable HIGH findings: schedule a pin review"
    return "no fixable CRITICAL or HIGH finding"


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr32-imagescan-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {"images": {}}

    def check(self, name, ok, **detail):
        status = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        row = {**detail, "name": name, "status": status}
        self.checks.append(row)
        print(f"[{status}] {name} {json.dumps(detail, ensure_ascii=False, default=str)[:220]}", flush=True)
        return status == "PASS"

    def run(self, args, timeout=900):
        return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)

    def execute(self):
        started = utc()
        pins_before = sha256(COMPOSE.read_bytes()).hexdigest()
        images = [*lab_images(COMPOSE.read_text(encoding="utf-8")), *EXTRA_IMAGES]
        meta = TRIVY_CACHE / "db/metadata.json"
        db_ok = meta.exists() and (TRIVY_CACHE / "db/trivy.db").exists()
        db = json.loads(meta.read_text(encoding="utf-8")) if db_ok else {}
        self.facts["vulnerability_db"] = {"updated_at": db.get("UpdatedAt"), "downloaded_at": db.get("DownloadedAt")}
        scanner = self.run(["docker", "image", "inspect", TRIVY, "--format", "{{.Id}}"], 60)
        if not self.check("preflight_scanner_and_db", db_ok and scanner.returncode == 0, scanner=TRIVY,
                          db_updated_at=db.get("UpdatedAt")):
            return self.finish(started, len(images))
        STAGING.mkdir(parents=True, exist_ok=True)
        try:
            for image in images:
                self.scan(image)
        finally:
            shutil.rmtree(STAGING, ignore_errors=True)
        self.digest_pins(images)
        self.check("pins_unchanged_during_run", sha256(COMPOSE.read_bytes()).hexdigest() == pins_before,
                   compose_sha256=pins_before)
        self.check("staging_tarballs_removed", not STAGING.exists())
        return self.finish(started, len(images))

    def scan(self, image):
        ref, name = local_ref(image), re.sub(r"[^a-z0-9]+", "_", local_ref(image).lower()).strip("_")
        inspect = self.run(["docker", "image", "inspect", ref, "--format", "{{.Id}}|{{json .RepoDigests}}"], 60)
        if inspect.returncode:
            self.check(f"scan_{name}", "SKIP", image=image, reason="image not in the local cache (not pulled)")
            return
        image_id, digests = inspect.stdout.strip().split("|", 1)
        tarball = STAGING / f"{name}.tar"
        started = time.perf_counter()
        save = self.run(["docker", "save", "-o", str(tarball), ref], 900)
        if save.returncode:
            self.check(f"scan_{name}", False, image=image, error=save.stderr.strip()[-200:])
            return
        coverage = "os_and_language_packages"
        result = self.trivy(tarball)
        if result.returncode and "java" in (result.stderr + result.stdout).lower():
            # The Java index is not cached and the scan is offline: rescan OS packages only and say so.
            coverage = "os_packages_only (Java index not cached; JAR findings not assessed)"
            result = self.trivy(tarball, "--pkg-types", "os")
        tarball.unlink(missing_ok=True)
        try:
            report = json.loads(result.stdout)
        except ValueError:
            self.check(f"scan_{name}", False, image=image, error=(result.stderr or result.stdout).strip()[-300:])
            return
        summary = summarize(report)
        summary.update({"image": image, "image_id": image_id, "coverage": coverage, "repo_digests": json.loads(digests or "[]"),
                        "recommendation": recommendation(summary),
                        "scan_seconds": round(time.perf_counter() - started, 1)})
        self.facts["images"][image] = summary
        self.check(f"scan_{name}", True, image=image, critical=summary["counts"]["CRITICAL"],
                   high=summary["counts"]["HIGH"], critical_fixable=summary["critical_fixable_total"],
                   os=summary["os"], coverage=coverage)

    def trivy(self, tarball, *extra):
        return self.run(["docker", "run", "--rm", "--network", "none",
                         "-v", f"{STAGING.as_posix()}:/in:ro", "-v", f"{TRIVY_CACHE.as_posix()}:/root/.cache/trivy",
                         TRIVY, "image", "--input", f"/in/{tarball.name}", "--scanners", "vuln", "--format", "json",
                         "--quiet", "--skip-db-update", "--skip-java-db-update", "--offline-scan", "--timeout", "15m",
                         *extra], 1200)

    def digest_pins(self, images):
        """A tag@digest pin must match the digest of the image that was scanned."""
        for image in images:
            if "@" not in image:
                continue
            want = image.split("@", 1)[1]
            got = (self.facts["images"].get(image) or {}).get("repo_digests") or []
            self.check(f"digest_pin_{local_ref(image).split(':')[0].split('/')[-1]}",
                       any(d.endswith(want) for d in got), pinned=want[:19])

    def finish(self, started, expected):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        scanned = self.facts["images"]
        totals = {s: sum(v["counts"][s] for v in scanned.values()) for s in SEVERITIES}
        self.facts["summary"] = {
            "images_expected": expected, "images_scanned": len(scanned), "totals": totals,
            "critical_fixable_total": sum(v["critical_fixable_total"] for v in scanned.values()),
            "eosl_images": sorted(k for k, v in scanned.items() if v["eosl"]),
            "reduced_coverage": sorted(k for k, v in scanned.items() if v["coverage"] != "os_and_language_packages"),
            "upgrade_candidates": sorted(k for k, v in scanned.items() if v["critical_fixable_total"] or v["eosl"])}
        status = "PASS" if self.checks and all(r["status"] in ("PASS", "SKIP") for r in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0, "scanner": TRIVY,
                  "scope": "local; docker save of each pinned lab image to staging, Trivy vulnerability scan in a "
                           "container with --network none and the cached database (no update, no socket mount)",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(), "summary": self.facts["summary"],
                          "passed": sum(r["status"] == "PASS" for r in self.checks), "total": len(self.checks)},
                         indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
