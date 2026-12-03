"""Storage and dependency manager for Cloud 360: who uses how much space, and where to clone.

  py -3.10 -B tools/storage_manager.py report [--deep]     # disks, Docker, Jarvis pool, lab images, caches
  py -3.10 -B tools/storage_manager.py duplicates          # same remote cloned in more than one place
  py -3.10 -B tools/storage_manager.py plan-clone owner/repo [owner/repo ...]

Read-only: nothing is deleted, pruned or moved. ``report`` saves its result to the
private area so the dashboard can show it without rescanning disks per request.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from time import monotonic
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUTPUT = ROOT / "_private/cloud360/storage/report.json"
JARVIS_CONFIG = Path.home() / ".claude/config/jarvis.json"
CONTINGENCY = ROOT / "_private/cloud360/jarvis-workspace"
JARVIS_BUDGET_GB = 30.0
OVERFLOW_ROOT = Path(os.environ.get("CLOUD360_REFERENCE_ROOT", "Q:/Cloud360/references"))
DRIVES = ("C:/", "D:/", "F:/", "G:/", "Q:/")
CACHES = {"uv": "D:/Claude Temp/cache/uv", "pip": "D:/Claude Temp/cache/pip", "npm": "D:/Claude Temp/cache/npm",
          "huggingface": "Q:/IA/Hugginface", "lab_staging": "D:/Claude Temp/staging/cloud360-labs"}
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
GB = 1024 ** 3


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def jarvis_pool():
    try:
        config = json.loads(JARVIS_CONFIG.read_text(encoding="utf-8"))
        return Path(config["repository_pool"])
    except (OSError, ValueError, KeyError):
        return Path("F:/Jarvis/repos")


def tree_size(path, budget_s=30.0):
    """Bytes under ``path`` with a time budget; returns (bytes, complete)."""
    total, started, stack = 0, monotonic(), [str(path)]
    while stack:
        if monotonic() - started > budget_s:
            return total, False
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total, True


def disks():
    rows = {}
    for drive in DRIVES:
        if Path(drive).exists():
            usage = shutil.disk_usage(drive)
            rows[drive[0]] = {"total_gb": round(usage.total / GB, 1), "used_gb": round(usage.used / GB, 1),
                              "free_gb": round(usage.free / GB, 1)}
    return rows


def docker_usage():
    try:
        result = subprocess.run(["docker", "system", "df", "--format", "{{json .}}"], capture_output=True,
                                text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"state": "BLOCKED", "reason": type(error).__name__}
    if result.returncode:
        return {"state": "BLOCKED", "reason": result.stderr.strip()[:200]}
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    return {"state": "OK", "types": {row["Type"]: {"total": row["TotalCount"], "active": row["Active"],
                                                  "size": row["Size"], "reclaimable": row["Reclaimable"]}
                                     for row in rows}}


def remote_of(repo):
    config = repo / ".git" / "config"
    if not config.is_file():
        return None
    match = re.search(r'\[remote "origin"\][^\[]*?url\s*=\s*(\S+)', config.read_text(encoding="utf-8", errors="replace"))
    return normalise_remote(match.group(1)) if match else None


def normalise_remote(url):
    url = url.strip().removesuffix(".git").rstrip("/")
    url = re.sub(r"^git@github\.com:", "https://github.com/", url)
    return url.lower()


def clone_dirs():
    """(location, path, remote) for every clone known to Cloud 360 and the Jarvis pool."""
    rows = []
    pool = jarvis_pool()
    if pool.is_dir():
        for entry in sorted(pool.iterdir()):
            if entry.is_dir():
                rows.append(("jarvis_pool", entry, remote_of(entry)))
    if CONTINGENCY.is_dir():
        for entry in sorted(CONTINGENCY.rglob(".git")):
            if entry.is_dir():
                rows.append(("cloud360_contingency", entry.parent, remote_of(entry.parent)))
    for entry in (ROOT / "repos").iterdir() if (ROOT / "repos").is_dir() else ():
        rows.append(("aws_project_submodule", entry, remote_of(entry) if (entry / ".git").is_dir() else None))
    return rows


def duplicates():
    by_remote = {}
    for location, path, remote in clone_dirs():
        if remote:
            by_remote.setdefault(remote, []).append({"location": location, "path": str(path)})
    return {remote: places for remote, places in sorted(by_remote.items()) if len(places) > 1}


def pool_report(deep, budget_s):
    pool = jarvis_pool()
    entries = [entry for entry in sorted(pool.iterdir()) if entry.is_dir()] if pool.is_dir() else []
    result = {"path": str(pool), "repos": len(entries), "budget_gb": JARVIS_BUDGET_GB}
    if not deep:
        result["size"] = "run with --deep to measure"
        return result
    sizes, complete, started = {}, True, monotonic()
    for entry in entries:
        remaining = budget_s - (monotonic() - started)
        if remaining <= 0:
            complete = False
            break
        size, done = tree_size(entry, min(remaining, 20.0))
        sizes[entry.name] = round(size / GB, 3)
        complete &= done
    used = round(sum(sizes.values()), 2)
    result.update(measured_gb=used, complete=complete, measured_repos=len(sizes),
                  budget_remaining_gb=round(JARVIS_BUDGET_GB - used, 2),
                  largest=sorted(sizes.items(), key=lambda item: -item[1])[:15])
    return result


def report(deep=False, budget_s=240.0):
    components = {}
    for name, path in (("aws_project_git", ROOT / ".git"), ("cloud360_private", ROOT / "_private"),
                       ("enterprise_submodule", ROOT / "repos/enterprise-automation")):
        size, complete = tree_size(path, 30.0)
        components[name] = {"path": str(path), "gb": round(size / GB, 3), "complete": complete}
    caches = {}
    for name, path in CACHES.items():
        if not Path(path).exists():
            caches[name] = {"path": path, "state": "ABSENT"}
        elif deep:
            size, complete = tree_size(path, 30.0)
            caches[name] = {"path": path, "gb": round(size / GB, 2), "complete": complete}
        else:
            caches[name] = {"path": path, "state": "PRESENT"}
    try:
        from tools import lab
        labs = lab.plan()
    except Exception as error:  # Docker down or compose unavailable
        labs = {"state": "BLOCKED", "reason": f"{type(error).__name__}: {str(error)[:160]}"}
    result = {"generated_utc": utc(), "deep": deep, "disks": disks(), "docker": docker_usage(),
              "jarvis_pool": pool_report(deep, budget_s), "components": components, "caches": caches,
              "lab_profiles": labs, "duplicates": duplicates(),
              "policy": {"jarvis_budget_gb": JARVIS_BUDGET_GB, "overflow_root": str(OVERFLOW_ROOT),
                         "never_clone_into": "G: (Google Drive sync)", "deletions": "never automatic"}}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def github_metadata(slug):
    request = Request(f"https://api.github.com/repos/{slug}",
                      headers={"Accept": "application/vnd.github+json", "User-Agent": "cloud360-storage-manager"})
    with urlopen(request, timeout=20) as response:
        data = json.loads(response.read())
    return {"size_mb": round(data["size"] / 1024, 1), "license": (data.get("license") or {}).get("spdx_id"),
            "default_branch": data.get("default_branch"), "archived": data.get("archived"),
            "pushed_at": data.get("pushed_at"), "stars": data.get("stargazers_count")}


def strategy(size_mb):
    if size_mb < 50:
        return "shallow clone (--depth 1)"
    if size_mb < 500:
        return "partial clone (--filter=blob:none --depth 1) + sparse checkout of the needed paths"
    return "reference only: use the pinned container image/package; clone sparse paths only if code reading is required"


def plan_clone(slugs, pool_used_gb=None):
    existing = {}
    for location, path, remote in clone_dirs():
        if remote:
            existing.setdefault(remote, []).append({"location": location, "path": str(path)})
    free = disks()
    rows = []
    for slug in slugs:
        if not REPO.fullmatch(slug):
            raise ValueError(f"invalid repository slug: {slug}")
        remote = normalise_remote(f"https://github.com/{slug}")
        row = {"repo": slug, "already_cloned": existing.get(remote, [])}
        if row["already_cloned"]:
            row["decision"] = "REUSE existing clone; do not duplicate"
            rows.append(row)
            continue
        try:
            meta = github_metadata(slug)
        except OSError as error:
            row.update(decision="BLOCKED: metadata unavailable", reason=type(error).__name__)
            rows.append(row)
            continue
        row.update(meta)
        row["strategy"] = strategy(meta["size_mb"])
        pool_free = free.get(str(jarvis_pool())[0].upper(), {}).get("free_gb", 0)
        fits_pool = meta["size_mb"] / 1024 < min(pool_free - 5, JARVIS_BUDGET_GB - (pool_used_gb or 0))
        row["destination"] = str(jarvis_pool() / slug.split("/")[1]) if fits_pool else \
            str(OVERFLOW_ROOT / slug.split("/")[1])
        row["decision"] = "CLONE_ALLOWED (registered by jarvis refresh)" if fits_pool else "OVERFLOW_ROOT"
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("report", "duplicates", "plan-clone"))
    parser.add_argument("repos", nargs="*")
    parser.add_argument("--deep", action="store_true", help="measure directory trees (slower)")
    parser.add_argument("--budget", type=float, default=240.0, help="seconds for the Jarvis pool scan")
    args = parser.parse_args()
    try:
        if args.command == "report":
            output = report(args.deep, args.budget)
        elif args.command == "duplicates":
            output = duplicates()
        else:
            if not args.repos:
                parser.error("name at least one owner/repo")
            output = plan_clone(args.repos)
    except (OSError, ValueError) as error:
        parser.exit(1, f"storage {args.command} failed: {error}\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
