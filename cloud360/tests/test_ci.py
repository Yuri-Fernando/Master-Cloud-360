import io
from pathlib import Path
import tarfile
import tempfile
import unittest

import yaml

from tools import ci

ROOT = Path(__file__).resolve().parents[2]


class CiTests(unittest.TestCase):
    def test_workflow_runs_the_same_entrypoint_without_secrets(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/cloud360-ci.yml").read_text(encoding="utf-8"))
        steps = workflow["jobs"]["gates"]["steps"]
        commands = " ".join(step.get("run", "") for step in steps)
        self.assertIn("python -B -m tools.ci --in-place", commands)
        self.assertIn("-r cloud360/requirements-ci.txt", commands)
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        self.assertNotIn("secrets.", (ROOT / ".github/workflows/cloud360-ci.yml").read_text(encoding="utf-8"))

    def test_requirements_cover_direct_imports_only(self):
        result = ci.requirements_cover(["yaml", "duckdb", "attrs", "contracts"], ROOT)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["imported"], ["duckdb", "yaml"])  # attrs is transitive, contracts is in the repo

    def test_direct_imports_find_known_packages(self):
        found = ci.direct_imports(ROOT)
        self.assertTrue({"duckdb", "yaml", "psutil"} <= found)
        self.assertFalse({"json", "cloud360", "tools"} & found)

    def test_every_pinned_line_is_exact(self):
        lines = [l for l in (ROOT / ci.REQUIREMENTS).read_text(encoding="utf-8").splitlines()
                 if l.strip() and not l.startswith("#")]
        self.assertTrue(lines and all("==" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
