"""Index local handoffs as untrusted data. Never execute or publish their contents."""

import argparse
from contextlib import contextmanager
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import os
import re
import stat
import tempfile
from zipfile import BadZipFile, ZipFile
from zlib import error as DecompressionError

ROOT = Path(__file__).resolve().parents[1]
LOCAL = Path("_private/cloud360/context")
INBOXES = ("handoff/inbox", "00_INBOX_REFERENCIAS", "docs/plans")
TEXT = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".rst", ".adoc"}
EXCLUDED = {".git", ".aws", ".codex", ".agents", ".terraform", ".state", ".kube",
            "_private", "node_modules", "venv", ".venv", "__pycache__", ".pytest_cache"}
SECRET = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|"
                    r"\b(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{20,}|"
                    r"(?im:\b(?:password|secret_access_key|api[_-]?key|token)[\x22']?\s*[:=]\s*[\x22']?[^\s\x22',}]{12,})")
VERSION = re.compile(r'(?im)^[ \t]*\{?[ \t]*["\x27]?(?:versão|version|schema_version)["\x27]?[ \t]*:[ \t]*["\x27]?v?(\d+(?:\.\d+){1,2})(?![\w.-])')
MAX_MEMBERS = 256
MAX_RATIO = 200


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_link(path):
    attrs = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024))


def safe_tree_path(path, root):
    return all(not is_link(part) for part in (path, *path.parents)
               if part != root and part.is_relative_to(root) and (part.exists() or part.is_symlink()))


def allowed_name(name):
    lower = name.lower()
    return (lower not in EXCLUDED and not lower.startswith(".env")
            and "tfstate" not in lower and "kubeconfig" not in lower
            and lower not in {"credentials", "credentials.json", "secrets.json", "secrets.yaml", "secrets.yml"})


def candidates(root, inboxes):
    for path in sorted(root.iterdir()):
        if allowed_name(path.name) and safe_tree_path(path, root) and path.is_file():
            yield path, "root"
    for location in inboxes:
        start = root / location
        if not safe_tree_path(start, root):
            raise ValueError(f"linked input directory: {location}")
        for base, dirs, files in os.walk(start):
            base = Path(base)
            dirs[:] = sorted(d for d in dirs if allowed_name(d) and safe_tree_path(base / d, root))
            for filename in sorted(files):
                path = base / filename
                if allowed_name(filename) and safe_tree_path(path, root) and path.is_file():
                    yield path, "inbox"


def describe(data):
    try:
        contents = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {"status": "invalid_utf8", "version": None, "potential_secret": None}
    secret = bool(SECRET.search(contents))
    version = VERSION.search(contents)
    return {"status": "review_required", "potential_secret": secret,
            "version": version[1] if version else None}


def member_path(name):
    path = PurePosixPath(name)
    raw = name.split("/")
    if (not name or path.is_absolute() or "\\" in name or ":" in name
            or any(not part or part in {".", ".."} or part != part.rstrip(" .")
                   or re.search(r'[\x00-\x1f<>|?*"]', part)
                   or PureWindowsPath(part).is_reserved() or not allowed_name(part) for part in raw)):
        return None
    return path


def atomic_json(path, value):
    atomic_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def atomic_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
        except BaseException:
            stream.close()
            temporary.unlink()
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def inspect_zip(data, limit, extraction):
    from io import BytesIO

    members = []
    try:
        with ZipFile(BytesIO(data)) as archive:
            files = [info for info in archive.infolist() if not info.is_dir()]
            if len(files) > MAX_MEMBERS or sum(info.file_size for info in files) > limit * 4:
                return [], "archive_limits"
            names = Counter(info.filename.casefold() for info in files)
            for info in files:
                name = info.filename
                item = {"path": name, "size": info.file_size, "status": "rejected"}
                members.append(item)
                relative = member_path(name)
                mode = stat.S_IFMT(info.external_attr >> 16)
                if (relative is None or mode not in (0, stat.S_IFREG) or info.flag_bits & 1
                        or names[name.casefold()] != 1 or info.file_size > limit
                        or info.file_size > max(1, info.compress_size) * MAX_RATIO):
                    continue
                if relative.suffix.lower() not in TEXT:
                    item["status"] = "unsupported_type"
                    continue
                with archive.open(info) as stream:
                    content = stream.read(limit + 1)
                if len(content) != info.file_size:
                    continue
                item.update(sha256=hashlib.sha256(content).hexdigest(), **describe(content))
                if extraction and item["status"] == "review_required" and not item["potential_secret"]:
                    target = extraction / item["sha256"] / relative.name
                    if not safe_tree_path(target, extraction.parent):
                        raise ValueError("linked extraction path")
                    atomic_bytes(target, content)
    except (BadZipFile, RuntimeError, NotImplementedError, OSError, DecompressionError):
        return members, "invalid_archive"
    return members, "review_required"


def inspect(path, limit, extraction):
    size = path.stat()
    result = {"size": size.st_size, "mtime_ns": size.st_mtime_ns,
              "extension": path.suffix.lower(), "sha256": None, "status": "unsupported_type"}
    if path.suffix.lower() not in TEXT | {".zip"} and path.name not in {".gitignore", ".gitmodules", "LICENSE"}:
        return result
    if size.st_size > limit:
        return {**result, "status": "too_large"}
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        return {**result, "status": "too_large"}
    result["sha256"] = hashlib.sha256(data).hexdigest()
    if path.suffix.lower() == ".zip":
        result["members"], result["status"] = inspect_zip(data, limit, extraction)
        return result
    return {**result, **describe(data)}


@contextmanager
def registry_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            from msvcrt import LK_NBLCK, locking
            locking(lock.fileno(), LK_NBLCK, 1)
        else:
            from fcntl import LOCK_EX, LOCK_NB, flock
            flock(lock.fileno(), LOCK_EX | LOCK_NB)
        yield


def load_registry(path):
    if not path.exists():
        return {"schema_version": 1, "files": {}, "history": []}
    registry = json.loads(path.read_text(encoding="utf-8"))
    if registry["schema_version"] != 1:
        raise ValueError("unsupported context registry schema")
    return registry


def fingerprint(entry):
    return (entry["sha256"], entry["status"], None if entry["sha256"] else entry["size"])


def scan(root, registry, limit, extract=False, inboxes=INBOXES):
    now = utc()
    entries = registry["files"]
    extraction = root / LOCAL / "extracted" if extract else None
    seen = set()
    for path, source in candidates(root, inboxes):
        name = path.relative_to(root).as_posix()
        seen.add(name)
        current = inspect(path, limit, extraction)
        previous = entries.get(name, {})
        active = previous.get("present", False)
        changed = not active or fingerprint(current) != fingerprint(previous)
        if changed:
            event = "modified" if active else "restored" if previous else "added"
            registry["history"].append({"at": now, "path": name, "event": event,
                                        "before": previous.get("sha256"), "after": current["sha256"]})
        entries[name] = {**current, "path": name, "source_type": source,
                         "first_seen": previous.get("first_seen", now), "last_seen": now,
                         "present": True, "privacy": "REVIEW_BEFORE_PUBLISH",
                         "decisions": previous.get("decisions", []),
                         "pending": changed or previous.get("pending", False)}
    for name in sorted(set(entries) - seen):
        entry = entries[name]
        if entry["present"]:
            entry.update(present=False, pending=True)
            registry["history"].append({"at": now, "path": name, "event": "removed",
                                        "before": entry["sha256"], "after": None})
    return registry


def acknowledge(registry, path, expected_hash, decision):
    entry = registry["files"].get(path)
    if entry is None or not entry["pending"] or entry["sha256"] != expected_hash:
        raise ValueError("path has no pending review for the supplied hash")
    at = utc()
    entry["decisions"].append({"at": at, "sha256": expected_hash, "decision": decision,
                               "present": entry["present"]})
    entry["pending"] = False
    registry["history"].append({"at": at, "path": path, "event": "acknowledged",
                                "after": expected_hash})


def report(registry):
    entries = registry["files"].values()
    counts = Counter(entry["status"] for entry in entries if entry["present"])
    return {"present": sum(entry["present"] for entry in entries),
            "pending": sum(entry["pending"] for entry in entries),
            "potential_secrets": sum(entry.get("potential_secret") is True or
                                     any(m.get("potential_secret") is True for m in entry.get("members", []))
                                     for entry in entries if entry["present"]),
            "statuses": dict(sorted(counts.items())),
            "history": dict(sorted(Counter(e["event"] for e in registry["history"]).items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scanner = commands.add_parser("scan")
    scanner.add_argument("--max-bytes", type=int, default=2 * 1024 * 1024)
    scanner.add_argument("--extract", action="store_true")
    commands.add_parser("diff")
    commands.add_parser("report")
    ack = commands.add_parser("ack")
    ack.add_argument("path")
    ack.add_argument("--sha256", required=True, help="hash from diff, or 'none' for entries without a hash")
    ack.add_argument("--decision", required=True, choices=["reviewed", "deferred", "rejected"])
    args = parser.parse_args()
    path = ROOT / LOCAL / "ROOT_FILE_REGISTRY.json"
    lock = path.with_suffix(".lock")
    if not safe_tree_path(path, ROOT) or not safe_tree_path(lock, ROOT):
        parser.error("linked registry path")
    try:
        if args.command in {"scan", "ack"}:
            with registry_lock(lock):
                registry = load_registry(path)
                if args.command == "scan":
                    if not 1 <= args.max_bytes <= 16 * 1024 * 1024:
                        parser.error("--max-bytes must be between 1 and 16777216")
                    scan(ROOT, registry, args.max_bytes, args.extract)
                else:
                    acknowledge(registry, args.path, None if args.sha256 == "none" else args.sha256, args.decision)
                atomic_json(path, registry)
        else:
            registry = load_registry(path)
        if args.command == "diff":
            changes = {event["path"]: event for event in registry["history"]
                       if event["event"] != "acknowledged"}
            output = {name: {**entry, "last_change": changes[name]}
                      for name, entry in registry["files"].items() if entry["pending"]}
        else:
            output = report(registry)
        print(json.dumps(output, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"context ingestion: {error}\n")


if __name__ == "__main__":
    main()
