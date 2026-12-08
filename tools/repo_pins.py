#!/usr/bin/env python
"""Local pin proof for the ecosystem repositories (closes the ecosystem_repos evidence gap).

  py -3.10 -B -m tools.repo_pins            # verify every pinned repo, write evidence
  py -3.10 -B -m tools.repo_pins --dry-run  # print the table only

Read-only and offline: it never fetches, pulls or clones. For each repo pinned in
``ecosystem/repos.json`` (and in the private registry, which never reaches public output) it checks:

- the pinned commit exists locally (``git cat-file -e <ref>^{commit}``);
- HEAD, whether HEAD contains the pin, and the dirty file count (``git status --porcelain``);
- submodule status;
- a LICENSE at the pin (absent means REUSE_PENDING: the lab uses adapters, not copied code);
- SHA-256 of the authorised files **as stored at the pinned commit** (``git show <ref>:<path>``).

The remote is never contacted, so every row also carries PIN_REMOTE_NOT_CHECKED. A pin is reviewed by a
person; this tool never rewrites it to HEAD.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "ecosystem" / "repos.json"
PRIVATE_MANIFEST = ROOT / "_private" / "cloud360" / "credit_risk" / "private_repos.json"
EVIDENCE = ROOT / "_private" / "cloud360" / "evidence" / "repo_pins"
BASES = {"portfolio": ROOT.parent, "projects_git": ROOT.parent.parent}
SHA = re.compile(r"[0-9a-f]{40}")
SECRET_IN_URL = re.compile(r"://[^/@\s]+@")
SAFE_NAME = re.compile(r"[^/\\]+")
# Repositories the credit risk lab cannot run without (TXT §4). Others are verified but optional.
REQUIRED = ("riskcredit", "creditscore", "ifrs17", "argus")
# Files whose bytes at the pin the lab depends on.
AUTHORISED = {
    "riskcredit": ["artifacts/champion/model_card.json", "artifacts/champion/feature_schema.json",
                   "artifacts/champion/xgboost-model.json", "artifacts/champion/golden_samples.json",
                   "artifacts/champion/reference_profile.json", "artifacts/champion/metrics.json",
                   "configs/v3.yaml", "configs/governance.yaml"],
    "creditscore": ["model_artifacts/riskcredit-v3/xgboost-model.json", "model_artifacts/riskcredit-v3/feature_schema.json",
                    "model_artifacts/riskcredit-v3/model_card.json", "src/mlops/features.py", "src/mlops/scoring.py",
                    "src/mlops/contract.py", "configs/lifecycle_policy.yaml"],
    "ifrs17": ["credit-risk-ecl-engine/reports/lifetime/summary.json",
               "credit-risk-ecl-engine/reports/lifetime/lifetime_pd_benchmark.csv"],
}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git(path: Path, *args: str, binary: bool = False):
    result = subprocess.run(["git", "-C", str(path), *args], capture_output=True)
    if result.returncode:
        return None
    return result.stdout if binary else result.stdout.decode("utf-8", "replace").strip()


def resolve(entry: dict) -> Path | None:
    """Local folder of a repo, or None when the entry would escape its base folder."""
    name = entry.get("local")
    base = BASES.get(entry.get("base", "portfolio"))
    if not name or base is None or not SAFE_NAME.fullmatch(name) or name in (".", ".."):
        return None
    folder = (base / name).resolve()
    return folder if folder.parent == base.resolve() else None


def verify(repo_id: str, entry: dict, private: bool = False, folder: Path | None = None) -> dict:
    url = entry.get("github", "")
    row = {"id": repo_id, "flags": ["PIN_REMOTE_NOT_CHECKED"], "required": repo_id in REQUIRED,
           "branch": entry.get("branch"), "pin": entry.get("ref")}
    if private:
        row["flags"].append("PRIVATE_RESTRICTED")
    if url and SECRET_IN_URL.search(url):
        row.update(status="REJECTED", reason="credential embedded in the remote URL")
        return row
    if not private:
        row["url"] = url
    folder = folder or resolve(entry)
    if folder is None:
        row.update(status="REJECTED", reason="local path escapes its base folder")
        return row
    if not (folder / ".git").exists():
        row.update(status="MISSING", reason="no local worktree")
        return row
    pin = entry.get("ref")
    if not pin or not SHA.fullmatch(pin):
        row.update(status="MISMATCH", reason="pin is not a full commit SHA")
        return row
    if git(folder, "cat-file", "-e", f"{pin}^{{commit}}") is None:
        row.update(status="MISMATCH", reason="pinned commit not present locally")
        return row
    head = git(folder, "rev-parse", "HEAD")
    dirty = [line for line in (git(folder, "status", "--porcelain") or "").splitlines() if line]
    contains = git(folder, "merge-base", "--is-ancestor", pin, "HEAD") is not None
    row.update(head=head, head_matches_pin=head == pin, head_contains_pin=contains, dirty_files=len(dirty))
    if dirty:
        row["flags"].append("DIRTY")
    if head != pin:
        row["flags"].append("HEAD_AHEAD_OF_PIN" if contains else "HEAD_DIVERGED_FROM_PIN")
    submodules = git(folder, "submodule", "status") or ""
    row["submodules"] = len([line for line in submodules.splitlines() if line.strip()])
    tree = git(folder, "ls-tree", "--name-only", pin) or ""
    license_file = next((name for name in tree.splitlines() if name.upper().startswith(("LICENSE", "COPYING"))), None)
    row["license_at_pin"] = license_file
    if not license_file:
        # The owner's written authorisation covers their own code; it does not cover client data.
        row["flags"].append("OWNER_REUSE_AUTHORISED" if entry.get("owner_reuse") else "REUSE_PENDING")
    files, missing = {}, []
    for path in AUTHORISED.get(repo_id, []):
        data = git(folder, "show", f"{pin}:{path}", binary=True)
        if data is None:
            missing.append(path)
        else:
            files[path] = {"sha256": sha256(data).hexdigest(), "bytes": len(data)}
    if files or missing:
        row["authorised_files"] = files
        row["authorised_missing"] = missing
    row["status"] = "MISMATCH" if missing else "PIN_LOCAL_VERIFIED"
    if missing:
        row["reason"] = "authorised file absent at the pin"
    return row


def public(row: dict) -> dict:
    """What may leave the private workspace: private rows lose URL, branch and file names."""
    if "PRIVATE_RESTRICTED" not in row["flags"]:
        return row
    keep = ("id", "status", "flags", "required", "head_matches_pin", "head_contains_pin", "dirty_files", "reason")
    return {key: row[key] for key in keep if key in row}


def run(dry_run: bool = False) -> dict:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = [verify(repo_id, entry) for repo_id, entry in manifest["repos"].items() if entry.get("ref")]
    if PRIVATE_MANIFEST.exists():
        private = json.loads(PRIVATE_MANIFEST.read_text(encoding="utf-8"))
        rows += [verify(repo_id, entry, private=True) for repo_id, entry in private.get("repos", {}).items()]
    master_dirty = [line for line in (git(ROOT, "status", "--porcelain") or "").splitlines() if line]
    required = {row["id"]: row["status"] for row in rows if row["required"]}
    missing_required = [name for name in REQUIRED if required.get(name) != "PIN_LOCAL_VERIFIED"]
    hard = [row["id"] for row in rows if row["status"] in ("MISMATCH", "REJECTED", "MISSING")]
    findings = sorted({flag for row in rows for flag in row["flags"]}
                      - {"PIN_REMOTE_NOT_CHECKED", "PRIVATE_RESTRICTED", "OWNER_REUSE_AUTHORISED"})
    status = "FAIL" if missing_required or hard else "PASS_WITH_FINDINGS" if findings else "PASS"
    record = {"run_id": f"cloud360-repo-pins-{uuid4().hex[:12]}", "finished_utc": utc(),
              "source_commit": git(ROOT, "rev-parse", "HEAD"), "worktree_dirty": bool(master_dirty),
              "status": status, "network": "none (no fetch, pull or clone)", "required": list(REQUIRED),
              "missing_required": missing_required, "hard_failures": hard, "findings": findings,
              "repos": [public(row) for row in rows]}
    if not dry_run:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=1, ensure_ascii=False, sort_keys=True).encode()
        path = EVIDENCE / f"{record['run_id']}.json"
        path.write_bytes(data)
        record["artifact"] = path.relative_to(ROOT).as_posix()
        record["sha256"] = sha256(data).hexdigest()
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    record = run(args.dry_run)
    for row in record["repos"]:
        print(f"{row['id']:<14} {row['status']:<20} {','.join(row['flags'])}")
    print(json.dumps({key: record.get(key) for key in ("run_id", "status", "artifact", "sha256", "missing_required",
                                                       "hard_failures", "findings")}, indent=1))
    return 0 if record["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
