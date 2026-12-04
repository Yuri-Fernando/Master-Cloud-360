"""Index approved public references; the clones live only in the Jarvis repository pool.

The private workspace keeps the index (registry/REPOS.json). Clones go to the pool named by
``repository_pool`` in ~/.claude/config/jarvis.json (default F:/Jarvis/repos), so the same
upstream is never cloned twice on this machine (owner decision, 2026-12-04).
"""

import argparse
from contextlib import nullcontext
from datetime import date
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile

from context_ingest import ROOT, atomic_json, is_link, registry_lock, safe_tree_path

FALLBACK = ROOT / "_private/cloud360/jarvis-workspace"
JARVIS_CONFIG = Path.home() / ".claude/config/jarvis.json"
REFERENCES = {
    "floci": ("floci-io", "Emulador AWS e comparação com o pin 2.4.0"),
    "floci-az": ("floci-io", "Emulador Azure para o laboratório Blob"),
    "floci-gcp": ("floci-io", "Emulador GCP para Storage e Pub/Sub"),
    "floci-oci": ("floci-io", "Referência OCI para etapa posterior"),
    "floci-ui": ("floci-io", "Arquitetura do console para o futuro dashboard"),
    "floci-cli": ("floci-io", "Referência para lifecycle local"),
    "floci-mcp-unofficial": ("pmaojo", "Leitura para a fase MCP"),
    "steampipe-mcp": ("turbot", "Leitura para a fase MCP"),
    "aws-emulator": ("aws", "Comparação documental de emuladores AWS"),
    "dvn-workshop-maio": ("kenerry-serain", "Referência DevOps do workshop"),
    "eks-express-iac": ("kenerry-serain", "Referência IaC e EKS"),
}


def repository_pool():
    """The Jarvis pool directory; clones are created and inspected only there."""
    try:
        pool = Path(json.loads(JARVIS_CONFIG.read_text(encoding="utf-8"))["repository_pool"])
    except (OSError, ValueError, KeyError):
        pool = Path("F:/Jarvis/repos")
    if pool.exists() and is_link(pool):
        raise ValueError("Jarvis pool must be a direct directory")
    return pool


def git(*args, cwd=None, anonymous=False):
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_OPTIONAL_LOCKS="0")
    options = ["-c", "core.hooksPath=" + os.devnull, "-c", "protocol.allow=never",
               "-c", "protocol.https.allow=always", "-c", "submodule.recurse=false", "-c", "core.longpaths=true"]
    if anonymous:
        options.extend(["-c", "credential.helper=", "-c", "credential.interactive=false"])
    return subprocess.run(["git", *options, *args], cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=120)


def value(*args, cwd):
    result = git(*args, cwd=cwd)
    if result.returncode:
        raise ValueError(f"git {args[0]} failed")
    return result.stdout.strip()


def remote(name):
    owner, _ = REFERENCES[name]
    return f"https://github.com/{owner}/{name}.git"


def workspace(jarvis_root):
    if jarvis_root is None:
        if not safe_tree_path(FALLBACK, ROOT) or git(
            "check-ignore", "--quiet", str(FALLBACK / "probe"), cwd=ROOT
        ).returncode:
            raise ValueError("fallback must be an ignored directory in this workspace")
        return FALLBACK, "PENDING_PRIVATE_JARVIS_INTEGRATION"
    if is_link(jarvis_root):
        raise ValueError("Jarvis root must be a direct directory")
    root = jarvis_root.resolve(strict=True)
    location = root / "workspaces/cloud360"
    if not safe_tree_path(location, root) or value("rev-parse", "--show-toplevel", cwd=root).casefold() != root.as_posix().casefold():
        raise ValueError("Jarvis root must be the root of its own Git worktree")
    origin = git("remote", "get-url", "origin", cwd=root)
    if "dubbern/jarvis" in origin.stdout.lower() or "dubbern:jarvis" in origin.stdout.lower():
        raise ValueError("public Jarvis documentation repository")
    if git("check-ignore", "--quiet", str(location / "probe"), cwd=root).returncode:
        raise ValueError("Jarvis must already ignore workspaces/cloud360")
    return location, "PRIVATE_WORKSPACE_SELECTED"


def license_info(repo, revision):
    result = value("ls-tree", "--name-only", revision, cwd=repo)
    for name in result.splitlines():
        if name.upper().split(".")[0] not in {"LICENSE", "LICENCE", "COPYING", "UNLICENSE"}:
            continue
        text = value("show", f"{revision}:{name}", cwd=repo)
        lower = text.lower()
        if "apache license" in lower and "version 2.0" in lower:
            identifier = "Apache-2.0"
        elif "permission is hereby granted, free of charge" in lower and "the software is provided" in lower:
            identifier = "MIT"
        elif "gnu general public license" in lower:
            identifier = "GPL-family (manual review)"
        else:
            identifier = "MANUAL_REVIEW"
        return {"id": identifier, "file": name}
    return {"id": "UNDECLARED", "file": None}


def clone(name, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".incoming-") as temp:
        staging = Path(temp) / "clone"
        options = ["--depth=1", "--no-checkout", "--no-recurse-submodules"]
        if name == "aws-emulator":
            options.append("--filter=blob:none")
        result = git("clone", *options, "--", remote(name), str(staging), cwd=temp, anonymous=True)
        if result.returncode:
            details = result.stderr.lower()
            category = "repository unavailable" if "not found" in details else (
                "network transfer failed" if "rpc failed" in details or "unable to access" in details else "Git error")
            raise ValueError(f"anonymous clone failed with exit {result.returncode}: {category}")
        staging.rename(destination)


def inspect_ref(name, destination, pin=None):
    if value("config", "--get", "remote.origin.url", cwd=destination) != remote(name):
        raise ValueError("unexpected origin")
    head = value("rev-parse", "HEAD", cwd=destination)
    commit = pin or head
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or value(
        "rev-parse", "--verify", f"{commit}^{{commit}}", cwd=destination
    ) != commit:
        raise ValueError("pin must name an existing commit by full SHA")
    promisor = git("config", "--bool", "--get", "remote.origin.promisor", cwd=destination)
    return {"commit": commit, "head_sha": head, "status": "PIN_DRIFT" if commit != head else "AVAILABLE",
            "partial_clone": promisor.stdout.strip() == "true",
            "branch": value("rev-parse", "--abbrev-ref", "HEAD", cwd=destination),
            "license": license_info(destination, commit)}


def author_refs():
    manifest = json.loads((ROOT / "ecosystem/repos.json").read_text(encoding="utf-8"))
    indexed = {"aws-project": {"url": manifest["master"]["github"], "local_path": str(ROOT),
                               "commit": value("rev-parse", "HEAD", cwd=ROOT),
                               "role": "workspace ativo", "mode": "existing"}}
    for name, entry in manifest["repos"].items():
        if name.startswith("course_"):
            continue
        path = ROOT / entry["path"] if "path" in entry else (
            ROOT.parent / entry["local"] if "local" in entry else None)
        record = {"url": entry["github"], "pin": entry.get("ref"), "role": entry["role"],
                  "status": "REFERENCE_ONLY", "mode": "existing" if path and (path / ".git").exists() else "reference"}
        if record["mode"] == "existing":
            record.update(local_path=str(path), checkout_sha=value("rev-parse", "HEAD", cwd=path),
                          branch=value("rev-parse", "--abbrev-ref", "HEAD", cwd=path))
            if "path" in entry:
                record["pin"] = value("ls-tree", "HEAD", entry["path"], cwd=ROOT).split()[2]
            record["status"] = "MATCH" if record["checkout_sha"] == record["pin"] else "PIN_DRIFT"
        indexed[name] = record
    return indexed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jarvis-root", type=Path, default=os.getenv("JARVIS_ROOT") or None,
                        help="verified private worktree with ignore already configured")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("scan", "sync", "status", "audit", "doctor"):
        sub = commands.add_parser(command)
        if command == "sync":
            sub.add_argument("--apply", action="store_true")
            sub.add_argument("repos", nargs="*", metavar="repo")
    pin = commands.add_parser("pin")
    pin.add_argument("repo", choices=REFERENCES)
    pin.add_argument("commit")
    pin.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        location, state = workspace(args.jarvis_root)
        manifest = location / "registry/REPOS.json"
        lock = manifest.with_suffix(".lock")
        if not all(safe_tree_path(path, location.parent) for path in (manifest, lock)):
            raise ValueError("linked workspace paths")
        pool = repository_pool()
        if args.command == "doctor":
            print(json.dumps({"workspace": str(location), "status": state, "repository_pool": str(pool),
                              "git": value("--version", cwd=ROOT)}, indent=2))
            return
        apply = getattr(args, "apply", False)
        with registry_lock(lock) if apply else nullcontext():
            data = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {
                "schema_version": 1, "references": {}, "authored": {}}
            if data.get("schema_version") != 1:
                raise ValueError("unsupported Jarvis registry schema")
            data["workspace_status"] = state
            if args.command == "status":
                print(json.dumps(data, indent=2, ensure_ascii=True))
                return
            names = list(REFERENCES)
            if args.command == "sync" and args.repos:
                names = args.repos
            if args.command == "pin":
                names = [args.repo]
            if any(name not in REFERENCES for name in names):
                parser.error("unknown reference")
            if args.command == "pin" and not re.fullmatch(r"[0-9a-f]{40}", args.commit):
                parser.error("pin must be a full lowercase SHA-1")
            if apply:
                data["authored"] = author_refs()
            problems = 0
            states = {}
            for name in names:
                local = pool / name
                previous = data["references"].get(name, {})
                record = {"url": remote(name), "local_path": str(local), "purpose": REFERENCES[name][1],
                          "privacy": "PUBLIC_UPSTREAM_PRIVATE_LOCAL_INDEX", "trust_level": "UNTRUSTED",
                          "usage_mode": "reference_only", "run_permission": "none",
                          "last_reviewed": date.today().isoformat()}
                try:
                    if not safe_tree_path(local, pool):
                        raise ValueError("linked clone destination")
                    if not local.exists() and args.command == "sync" and apply:
                        clone(name, local)
                    if local.exists():
                        if not (local / ".git").is_dir() or not safe_tree_path(local / ".git", pool):
                            raise ValueError("destination is not a standalone clone")
                        revision = args.commit if args.command == "pin" else previous.get("commit")
                        record.update(inspect_ref(name, local, revision))
                    else:
                        record.update(status="MISSING" if args.command == "pin" else "PENDING_CLONE")
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    record.update(status="BLOCKED", reason=type(error).__name__)
                    if isinstance(error, ValueError):
                        record["reason"] = str(error)
                    if previous.get("commit"):
                        record["commit"] = previous["commit"]
                states[name] = record
                if record["status"] != "AVAILABLE":
                    problems += 1
                if apply and not (args.command == "pin" and record["status"] in {"BLOCKED", "MISSING"}):
                    data["references"][name] = record
                    atomic_json(manifest, data)
            print(json.dumps({"workspace_status": state, "apply": apply, "references": states}, indent=2, ensure_ascii=True))
            if problems and (apply or args.command == "audit"):
                raise SystemExit(1)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"jarvis workspace: {error}\n")


if __name__ == "__main__":
    main()
