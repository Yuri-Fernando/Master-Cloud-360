"""Pin proof: correct pin, mismatch, missing path, dirty tree, secret in URL, traversal, private rows, offline."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools import repo_pins


def sh(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


class RepoPinTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        sh(self.repo, "init", "-q")
        sh(self.repo, "config", "user.email", "lab@example.invalid")
        sh(self.repo, "config", "user.name", "lab")
        (self.repo / "a.txt").write_text("v1", encoding="utf-8")
        sh(self.repo, "add", "a.txt")
        sh(self.repo, "commit", "-q", "-m", "one")
        self.pin = sh(self.repo, "rev-parse", "HEAD")

    def tearDown(self):
        self.tmp.cleanup()

    def entry(self, **extra):
        return {"github": "https://github.com/example/repo.git", "ref": self.pin, "branch": "main", **extra}

    def test_correct_pin_is_verified_and_flags_missing_license(self):
        row = repo_pins.verify("x", self.entry(), folder=self.repo)
        self.assertEqual(row["status"], "PIN_LOCAL_VERIFIED")
        self.assertTrue(row["head_matches_pin"])
        self.assertIn("PIN_REMOTE_NOT_CHECKED", row["flags"])
        self.assertIn("REUSE_PENDING", row["flags"])

    def test_owner_authorisation_replaces_reuse_pending(self):
        row = repo_pins.verify("x", self.entry(owner_reuse="sim"), folder=self.repo)
        self.assertIn("OWNER_REUSE_AUTHORISED", row["flags"])
        self.assertNotIn("REUSE_PENDING", row["flags"])

    def test_unknown_pin_is_a_mismatch(self):
        row = repo_pins.verify("x", self.entry(ref="0" * 40), folder=self.repo)
        self.assertEqual(row["status"], "MISMATCH")

    def test_short_pin_is_refused(self):
        row = repo_pins.verify("x", self.entry(ref=self.pin[:8]), folder=self.repo)
        self.assertEqual(row["status"], "MISMATCH")

    def test_missing_worktree(self):
        row = repo_pins.verify("x", self.entry(), folder=Path(self.tmp.name) / "absent")
        self.assertEqual(row["status"], "MISSING")

    def test_dirty_tree_and_head_ahead_are_flagged_not_rewritten(self):
        (self.repo / "a.txt").write_text("v2", encoding="utf-8")
        sh(self.repo, "commit", "-q", "-am", "two")
        (self.repo / "b.txt").write_text("untracked", encoding="utf-8")
        row = repo_pins.verify("x", self.entry(), folder=self.repo)
        self.assertEqual(row["status"], "PIN_LOCAL_VERIFIED")
        self.assertIn("DIRTY", row["flags"])
        self.assertIn("HEAD_AHEAD_OF_PIN", row["flags"])
        self.assertEqual(row["pin"], self.pin)

    def test_authorised_file_is_hashed_at_the_pin_not_the_worktree(self):
        repo_pins.AUTHORISED["unit"] = ["a.txt", "gone.txt"]
        try:
            (self.repo / "a.txt").write_text("changed in worktree", encoding="utf-8")
            row = repo_pins.verify("unit", self.entry(), folder=self.repo)
        finally:
            del repo_pins.AUTHORISED["unit"]
        self.assertEqual(row["authorised_files"]["a.txt"]["bytes"], 2)
        self.assertEqual(row["authorised_missing"], ["gone.txt"])
        self.assertEqual(row["status"], "MISMATCH")

    def test_credential_in_url_is_rejected_and_not_echoed(self):
        row = repo_pins.verify("x", self.entry(github="https://user:token@example.com/x/y.git"), folder=self.repo)
        self.assertEqual(row["status"], "REJECTED")
        self.assertNotIn("url", row)

    def test_path_traversal_is_rejected(self):
        for name in ("../escape", "..", "a/b", "a\\b", ""):
            self.assertIsNone(repo_pins.resolve({"local": name}), name)
        self.assertIsNone(repo_pins.resolve({"local": "ok", "base": "elsewhere"}))
        row = repo_pins.verify("x", {"github": "", "ref": self.pin, "local": "../escape"})
        self.assertEqual(row["status"], "REJECTED")

    def test_private_row_loses_url_branch_and_files(self):
        row = repo_pins.verify("p", self.entry(), private=True, folder=self.repo)
        self.assertNotIn("url", row)
        out = repo_pins.public(row)
        self.assertEqual(set(out) - {"id", "status", "flags", "required", "head_matches_pin", "head_contains_pin",
                                     "dirty_files", "reason"}, set())
        self.assertIn("PRIVATE_RESTRICTED", out["flags"])

    def test_tool_never_contacts_a_remote(self):
        source = Path(repo_pins.__file__).read_text(encoding="utf-8")
        for verb in ('"fetch"', '"pull"', '"clone"', '"ls-remote"', '"push"'):
            self.assertNotIn(verb, source)


if __name__ == "__main__":
    unittest.main()
