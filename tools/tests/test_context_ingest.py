import hashlib
import json
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import context_ingest as context


class ContextIngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.registry = context.load_registry(self.root / "missing.json")

    def scan(self, limit=8192, extract=False):
        return context.scan(self.root, self.registry, limit, extract)

    def test_scan_records_hash_version_and_review_history(self):
        data = '{"schema_version": "1.2.0"}'
        path = self.root / "catalog.json"
        path.write_text(data, encoding="utf-8")
        self.scan()
        entry = self.registry["files"]["catalog.json"]
        old = hashlib.sha256(data.encode()).hexdigest()
        self.assertEqual(entry["sha256"], old)
        self.assertEqual(entry["version"], "1.2.0")
        context.acknowledge(self.registry, "catalog.json", old, "reviewed")
        self.scan()
        self.assertEqual(context.report(self.registry)["pending"], 0)
        path.write_text("new revision", encoding="utf-8")
        self.scan()
        with self.assertRaises(ValueError):
            context.acknowledge(self.registry, "catalog.json", old, "reviewed")
        self.assertEqual(self.registry["history"][-1]["before"], old)
        self.assertEqual(self.registry["files"]["catalog.json"]["decisions"][0]["decision"], "reviewed")

    def test_removed_and_restored_are_new_review_events(self):
        file = self.root / "notes.md"
        file.write_text("initial")
        self.scan()
        file.unlink()
        self.scan()
        self.assertFalse(self.registry["files"]["notes.md"]["present"])
        self.assertEqual(self.registry["history"][-1]["event"], "removed")
        file.write_text("initial")
        self.scan()
        self.assertEqual(self.registry["history"][-1]["event"], "restored")

    def test_scope_and_private_or_unsupported_inputs(self):
        inbox = self.root / "00_INBOX_REFERENCIAS/subdir"
        inbox.mkdir(parents=True)
        for name in (".env", "default.tfstate", "notes.md", "large.txt", "installer.msi", "invalid.txt"):
            (inbox / name).write_bytes(b"x" * 500 if name == "large.txt" else b"\xff" if name == "invalid.txt" else b"abc")
        (self.root / "_private").mkdir()
        (self.root / "_private/sensitive.md").write_text("secret")
        self.scan(limit=100)
        files = self.registry["files"]
        self.assertEqual(set(files), {f"00_INBOX_REFERENCIAS/subdir/{name}" for name in
                                      ("notes.md", "large.txt", "installer.msi", "invalid.txt")})
        self.assertEqual(files["00_INBOX_REFERENCIAS/subdir/large.txt"]["status"], "too_large")
        self.assertEqual(files["00_INBOX_REFERENCIAS/subdir/invalid.txt"]["status"], "invalid_utf8")
        self.assertIsNone(files["00_INBOX_REFERENCIAS/subdir/installer.msi"]["sha256"])

    def test_archive_limits_and_extraction(self):
        symlink = ZipInfo("link.md")
        symlink.create_system = 3
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        secret = "ghp_" + "S" * 30
        with ZipFile(self.root / "source.zip", "w", compression=ZIP_DEFLATED) as archive:
            for name in ("../escape.md", "/absolute.md", "C:/drive.txt", "aux.md",
                         "nested/.env", "case.md", "Case.MD", "file:stream.md", "nested//file.txt"):
                archive.writestr(name, "skip")
            archive.writestr(symlink, "target")
            archive.writestr("data/good.md", "safe content")
            archive.writestr("data/secret.md", secret)
            archive.writestr("data/script.py", "raise SystemExit")
            archive.writestr("data/bomb.txt", "x" * 8000)
        self.scan()
        self.assertFalse((self.root / context.LOCAL / "extracted").exists())
        self.scan(extract=True)
        members = {m["path"]: m for m in self.registry["files"]["source.zip"]["members"]}
        good = members.pop("data/good.md")
        protected = members.pop("data/secret.md")
        self.assertTrue(protected["potential_secret"])
        self.assertEqual(members.pop("data/script.py")["status"], "unsupported_type")
        self.assertTrue(all(m["status"] == "rejected" for m in members.values()))
        extracted = list((self.root / context.LOCAL / "extracted").glob("*/*"))
        self.assertEqual(extracted, [self.root / context.LOCAL / "extracted" / good["sha256"] / "good.md"])
        self.assertEqual(extracted[0].read_text(), "safe content")
        self.assertNotIn(secret, json.dumps(self.registry))

    def test_corrupt_and_oversized_archives(self):
        (self.root / "invalid.zip").write_bytes(b"invalid")
        with ZipFile(self.root / "limit.zip", "w") as archive:
            for index in range(context.MAX_MEMBERS + 1):
                archive.writestr(f"{index}.md", "")
        self.scan(128 * 1024)
        self.assertEqual(self.registry["files"]["invalid.zip"]["status"], "invalid_archive")
        self.assertEqual(self.registry["files"]["limit.zip"]["status"], "archive_limits")

    def test_atomic_registry_roundtrip(self):
        path = self.root / "_private/registry.json"
        context.atomic_json(path, self.registry)
        context.atomic_json(path, self.registry)
        self.assertEqual(context.load_registry(path), self.registry)
        self.assertEqual(list(path.parent.iterdir()), [path])
