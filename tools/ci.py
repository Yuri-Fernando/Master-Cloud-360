"""PR-30 · Cloud 360 CI: one entrypoint for GitHub Actions and for a local run on a clean copy.

  py -3.10 -B -m tools.ci                 # local: git archive HEAD -> staging, run every gate there, record evidence
  python -B -m tools.ci --in-place        # CI runner: the checkout is already clean, run the gates here

Gates (each PASS, FAIL or SKIP with the reason):
  unit_suite           every cloud360/tests/test_*.py, in a fresh interpreter, without _private or the inbox
  references_offline   tools.references check (registry invariants, Markdown current)
  market_matrix        tools.market_matrix check (SKIP without the private capability seed)
  integration_audit    tools.integration_audit: no broken wiring
  compose_config       docker compose config on the lab file, placeholders for every required variable
                       (SKIP without Docker)
The local mode also lists the third-party packages the suite really imported, which is how
cloud360/requirements-ci.txt is kept honest.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
STAGING = Path(os.getenv("CLOUD360_STAGING", "D:/Claude Temp/staging"))
EVIDENCE = ROOT / "_private/cloud360/evidence/pr30"
REQUIREMENTS = "cloud360/requirements-ci.txt"
PROBE = """
import sys, unittest, json, pathlib
names = sorted(p.as_posix()[:-3].replace('/', '.') for p in pathlib.Path('cloud360/tests').glob('test_*.py'))
suite = unittest.defaultTestLoader.loadTestsFromNames(names)
result = unittest.TextTestRunner(stream=open('/dev/null' if sys.platform != 'win32' else 'NUL', 'w'), verbosity=0).run(suite)
std = set(sys.stdlib_module_names) | {'cloud360', 'tools', '__main__'}
third = sorted({m.split('.')[0] for m in list(sys.modules) if m.split('.')[0] not in std and not m.startswith('_')})
print(json.dumps({'ran': result.testsRun, 'failures': [str(t) for t, _ in result.failures],
                  'errors': [str(t) for t, _ in result.errors], 'skipped': len(result.skipped),
                  'skip_reasons': sorted({r for _, r in result.skipped}), 'third_party': third}))
"""


def run(args, cwd, env=None, timeout=900):
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout,
                            encoding="utf-8", errors="replace")
    return result.returncode, result.stdout, result.stderr


def clean_copy():
    """git archive HEAD (tracked files only: no _private, no inbox, no submodule content) into staging."""
    commit = run(["git", "rev-parse", "HEAD"], ROOT)[1].strip()
    target = STAGING / f"cloud360-ci-{commit[:12]}-{uuid4().hex[:6]}"
    archive = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, capture_output=True, timeout=300,
                             check=True).stdout
    target.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        members = []
        for member in tar.getmembers():  # tracked files only; refuse anything that could escape the target
            parts = Path(member.name).parts
            if member.name.startswith(("/", "\\")) or ".." in parts or not (member.isfile() or member.isdir()):
                continue
            members.append(member)
        tar.extractall(target, members=members)
    return target, commit


def gate_unit_suite(where, env):
    code, out, err = run([sys.executable, "-B", "-c", PROBE], where, env, timeout=1800)
    line = next((l for l in reversed(out.splitlines()) if l.startswith("{")), None)
    if line is None:
        return {"status": "FAIL", "error": (err or out)[-600:]}, []
    data = json.loads(line)
    ok = not data["failures"] and not data["errors"] and data["ran"] > 0
    return {"status": "PASS" if ok else "FAIL", **{k: data[k] for k in ("ran", "skipped", "skip_reasons", "failures",
                                                                         "errors")}}, data["third_party"]


def gate_module(where, env, module, *args, skip_on=None):
    code, out, err = run([sys.executable, "-B", "-m", module, *args], where, env)
    if code and skip_on and skip_on in (out + err):
        return {"status": "SKIP", "reason": skip_on}
    return {"status": "PASS" if code == 0 else "FAIL", "tail": (out + err).strip()[-400:]}


def gate_audit(where, env):
    code, out, err = run([sys.executable, "-B", "-m", "tools.integration_audit"], where, env)
    try:
        summary = json.loads(out)["summary"]
    except (json.JSONDecodeError, KeyError):
        return {"status": "FAIL", "tail": (out + err)[-400:]}
    return {"status": "PASS" if summary["broken"] == 0 else "FAIL", **summary}


def gate_compose(where):
    if shutil.which("docker") is None:
        return {"status": "SKIP", "reason": "docker not available"}
    compose = (where / "cloud360/labs/compose.yml").read_text(encoding="utf-8")
    names = set(re.findall(r"\$\{([A-Z0-9_]+):\?", compose))
    env = {**os.environ, **{name: ("/tmp/cloud360-ci-lab" if name.endswith("_DIR") else "ci-placeholder") for name in names}}
    code, out, err = run(["docker", "compose", "-f", "cloud360/labs/compose.yml", "--profile", "*", "config", "--quiet"],
                         where, env, timeout=120)
    return {"status": "PASS" if code == 0 else "FAIL", "tail": err.strip()[-300:] or None}


def gates(where):
    env = {**os.environ, "PYTHONPATH": str(where), "PYTHONDONTWRITEBYTECODE": "1", "CLOUD360_CI": "1"}
    unit, third = gate_unit_suite(where, env)
    return {
        "unit_suite": unit,
        "references_offline": gate_module(where, env, "tools.references", "check"),
        "market_matrix": gate_module(where, env, "tools.market_matrix", "check", skip_on="source capabilities is missing"),
        "integration_audit": gate_audit(where, env),
        "compose_config": gate_compose(where),
    }, third


def direct_imports(where):
    """Top-level third-party packages imported by cloud360/ and tools/ code (not by their dependencies)."""
    import ast
    local = {p.name for p in where.iterdir() if p.is_dir()} | {"cloud360", "tools"}
    found = set()
    for path in [*(where / "cloud360").rglob("*.py"), *(where / "tools").glob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else                 [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else []
            found |= {n.split(".")[0] for n in names}
    return found - set(sys.stdlib_module_names) - local


def requirements_cover(third, where):
    """Every package the code imports directly and the suite really loaded must be pinned in requirements-ci.txt."""
    third = sorted(set(third) & direct_imports(where))
    path = where / REQUIREMENTS
    if not path.exists():
        return {"status": "FAIL", "missing_file": REQUIREMENTS}
    pinned = path.read_text(encoding="utf-8")
    aliases = {"yaml": "pyyaml", "sklearn": "scikit-learn", "google": "google-", "dateutil": "python-dateutil"}
    missing = [m for m in third if aliases.get(m, m).lower().replace("_", "-") not in pinned.lower()]
    return {"status": "PASS" if not missing else "FAIL", "imported": third, "missing": missing}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--in-place", action="store_true", help="run in the current checkout (CI runner)")
    args = parser.parse_args(argv)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if args.in_place:
        where, commit = ROOT, run(["git", "rev-parse", "HEAD"], ROOT)[1].strip()
    else:
        where, commit = clean_copy()
    results, third = gates(where)
    results["requirements_cover_imports"] = requirements_cover(third, where)
    status = "PASS" if all(r["status"] in ("PASS", "SKIP") for r in results.values()) else "FAIL"
    print(json.dumps({name: {k: v for k, v in r.items() if k in ("status", "ran", "skipped", "reason", "missing",
                                                                 "broken", "failures", "errors")}
                      for name, r in results.items()}, ensure_ascii=False, indent=1))
    if args.in_place:
        return 0 if status == "PASS" else 1
    dirty = bool(run(["git", "status", "--porcelain", "--", "cloud360", "tools", ".github"], ROOT)[1].strip())
    run_id = f"cloud360-pr30-ci-{uuid4().hex[:12]}"
    record = {"run_id": run_id, "status": status, "started_utc": started,
              "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source_commit": commit,
              "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
              "scope": "local; git archive of HEAD (tracked files only, no _private, no inbox, no submodules) in "
                       "staging; the same gates the GitHub workflow runs", "python": sys.version.split()[0],
              "checks": [{"name": name, **r} for name, r in results.items()], "facts": {"third_party_imports": third}}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    body = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False).encode()
    target = EVIDENCE / f"{run_id}.json"
    target.write_bytes(body)
    shutil.rmtree(where, ignore_errors=True)  # the staging copy this run created
    print(json.dumps({"status": status, "artifact": target.relative_to(ROOT).as_posix(),
                      "sha256": sha256(body).hexdigest()}, indent=1))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
