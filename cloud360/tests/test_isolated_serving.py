"""Isolated serving of the RiskCredit champion: a tampered model is refused before loading (needs Docker + image)."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from cloud360.credit_risk import isolated_serving as iso
from cloud360.credit_risk import riskcredit as rc


def _image_ready() -> bool:
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", iso.IMAGE], capture_output=True).returncode == 0


@unittest.skipUnless(_image_ready(), f"docker image {iso.IMAGE} not built")
class IsolatedServingTest(unittest.TestCase):
    def test_tampered_model_refused_and_genuine_served_with_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                bad = iso.run(Path(tmp) / "tamper", tamper=True)
            except rc.SourceError as exc:
                self.skipTest(f"RiskCredit pin unavailable: {exc}")
            self.assertTrue(bad["tamper_refused"], bad)
            good = iso.run(Path(tmp) / "ok")
        self.assertTrue(good["ok"], good["checks"])
        self.assertEqual(good["approval_status"], "PendingManualApproval")


if __name__ == "__main__":
    unittest.main()
