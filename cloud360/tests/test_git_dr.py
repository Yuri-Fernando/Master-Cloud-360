"""Git DR Lab: the sandbox guards hold and every incident is recovered (runs real git in a temp directory)."""
from pathlib import Path
import shutil
import tempfile
import unittest

from cloud360.data_engineering import git_dr


@unittest.skipUnless(shutil.which("git"), "git not installed")
class GitDrTest(unittest.TestCase):
    def test_guard_refuses_paths_and_network_remotes_outside_sandbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            sb = git_dr.Sandbox(Path(tmp) / "lab")
            with self.assertRaisesRegex(RuntimeError, "outside the sandbox"):
                sb.git(Path(tmp), "status")
            with self.assertRaisesRegex(RuntimeError, "network remote"):
                sb.git(sb.root, "clone", "https://example.invalid/repo.git", "x")
            git_dr._force_rmtree(sb.root)

    def test_guard_refuses_sandbox_inside_existing_work_tree(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:  # an outer work tree of its own, wherever the suite runs
            subprocess.run(["git", "init", "-q", tmp], check=True)
            target = Path(tmp) / "__git_dr_should_not_exist__"
            with self.assertRaisesRegex(RuntimeError, "inside an existing git work tree"):
                git_dr.Sandbox(target)
            if target.exists():
                target.rmdir()

    def test_hook_is_generated_from_policy(self):
        hook = git_dr.pre_receive_hook(git_dr.POLICY)
        self.assertIn("refs/heads/main)", hook)
        self.assertIn("merge-base --is-ancestor", hook)
        self.assertIn("refs/tags/v*)", hook)
        payload = git_dr.github_payload(git_dr.POLICY)["main"]
        self.assertFalse(payload["allow_force_pushes"])
        self.assertEqual(payload["required_pull_request_reviews"]["required_approving_review_count"], 1)

    def test_all_incidents_recovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = git_dr.run(Path(tmp) / "run")
            self.assertFalse((Path(tmp) / "run").exists())  # sandbox removed
        failed = [k for k, v in result["checks"].items() if not v]
        self.assertEqual(failed, [])
        self.assertEqual(len(result["incidents"]), 11)


if __name__ == "__main__":
    unittest.main()
