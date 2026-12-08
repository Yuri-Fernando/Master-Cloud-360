"""Backup restore test (REAUDITORIA §8.2): safe extraction, names-only .env reading, manifest check. Offline."""

from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest

from tools import oracle_restore as restore


def archive(entries):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, kind in entries:
            info = tarfile.TarInfo(name)
            info.type = kind
            if kind == tarfile.SYMTYPE:
                info.linkname = "/etc/passwd"
            tar.addfile(info, io.BytesIO(b"") if kind == tarfile.REGTYPE else None)
    buffer.seek(0)
    return tarfile.open(fileobj=buffer, mode="r:gz")


class SafeExtractionTests(unittest.TestCase):
    def test_traversal_absolute_and_links_are_refused(self):
        tar = archive([("cloud360/ok.txt", tarfile.REGTYPE), ("../evil", tarfile.REGTYPE),
                       ("/abs", tarfile.REGTYPE), ("cloud360/link", tarfile.SYMTYPE),
                       ("cloud360/dev", tarfile.CHRTYPE), ("cloud360", tarfile.DIRTYPE)])
        self.assertEqual(restore.unsafe_members(tar), ["../evil", "/abs", "cloud360/link", "cloud360/dev"])

    def test_plain_archive_is_safe(self):
        self.assertEqual(restore.unsafe_members(archive([("a/b.txt", tarfile.REGTYPE)])), [])


class EnvNamesTests(unittest.TestCase):
    def test_only_names_come_back(self):
        text = "# comentário\nCLOUD360_VERSION=abc123\nexport CLOUD360_PUBLIC_HOST=host.example\n\nlinha solta\n"
        names = restore.env_names(text)
        self.assertEqual(names, ["CLOUD360_PUBLIC_HOST", "CLOUD360_VERSION"])
        self.assertNotIn("abc123", json.dumps(names))


class ManifestTests(unittest.TestCase):
    def test_changed_and_missing_files_are_reported(self):
        with TemporaryDirectory() as folder:
            bundle = Path(folder)
            (bundle / "a.txt").write_text("a", encoding="utf-8")
            (bundle / "b.txt").write_text("b", encoding="utf-8")
            files = {"a.txt": sha256(b"a").hexdigest(), "b.txt": sha256(b"x").hexdigest(), "c.txt": "0" * 64}
            (bundle / "MANIFEST.json").write_text(json.dumps({"git_sha": "x", "files": files}), encoding="utf-8")
            _, bad = restore.manifest_mismatches(bundle)
        self.assertEqual(sorted(bad), ["b.txt", "c.txt"])


class ScopeTests(unittest.TestCase):
    def test_restore_never_opens_a_remote_session(self):
        source = Path(restore.__file__).read_text(encoding="utf-8")
        for forbidden in ("ssh", "Remote(", "oracle_showcase.deploy", "tailscale"):
            self.assertNotIn(forbidden, source.replace("touches_vps", ""))


if __name__ == "__main__":
    unittest.main()
