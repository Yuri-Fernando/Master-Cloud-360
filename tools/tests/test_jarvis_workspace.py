from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import jarvis_workspace as jarvis


class JarvisWorkspaceTests(unittest.TestCase):
    def test_reference_urls_are_explicit_https_github(self):
        self.assertEqual(jarvis.remote("floci-az"), "https://github.com/floci-io/floci-az.git")
        with self.assertRaises(KeyError):
            jarvis.remote("../unknown")

    def test_default_sync_does_not_clone_or_write(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(jarvis, "workspace", return_value=(root, "TEST")), \
                 patch.object(jarvis, "repository_pool", return_value=root / "pool"), \
                 patch.object(jarvis, "clone") as clone, \
                 patch.object(sys, "argv", ["jarvis_workspace.py", "sync", "floci"]), \
                 patch("builtins.print"):
                jarvis.main()
            clone.assert_not_called()
            self.assertFalse((root / "registry").exists())

    def test_clones_live_in_the_jarvis_pool(self):
        with TemporaryDirectory() as folder:
            config = Path(folder) / "jarvis.json"
            config.write_text('{"repository_pool": "%s"}' % (Path(folder) / "pool").as_posix(), encoding="utf-8")
            with patch.object(jarvis, "JARVIS_CONFIG", config):
                self.assertEqual(jarvis.repository_pool(), Path(folder) / "pool")
            with patch.object(jarvis, "JARVIS_CONFIG", Path(folder) / "missing.json"):
                self.assertEqual(jarvis.repository_pool(), Path("F:/Jarvis/repos"))

    def test_existing_clone_with_unexpected_origin_rejected(self):
        with patch.object(jarvis, "value", return_value="https://github.com/other/clone.git"):
            with self.assertRaisesRegex(ValueError, "unexpected origin"):
                jarvis.inspect_ref("floci", Path("."))
