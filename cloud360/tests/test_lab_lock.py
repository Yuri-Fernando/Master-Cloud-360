"""Proofs run one at a time on the shared lab project (REAUDITORIA §9): cross-process lock in tools.lab."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tools import lab

ROOT = Path(__file__).resolve().parents[2]
HOLDER = ("import sys, time; from pathlib import Path; from tools import lab; "
          "lab.LOCK = Path(sys.argv[1]); lab.STATE = lab.LOCK.parent; lab.acquire_lab('holder'); "
          "print('held', flush=True); time.sleep(30)")


class LabLockTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.lock = Path(self.folder.name) / "lab.lock"
        env = {k: v for k, v in os.environ.items() if k != lab.LOCK_ENV}
        self.patches = [mock.patch.object(lab, "LOCK", self.lock), mock.patch.object(lab, "STATE", self.lock.parent),
                        mock.patch.object(lab, "_lock_handle", None), mock.patch.dict(os.environ, env, clear=True)]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        if lab._lock_handle is not None:
            lab._lock_handle.close()
        for patch in reversed(self.patches):
            patch.stop()
        self.folder.cleanup()

    def test_second_process_is_refused_while_the_first_holds_the_lab(self):
        child = subprocess.Popen([sys.executable, "-B", "-c", HOLDER, str(self.lock)], cwd=ROOT,
                                 stdout=subprocess.PIPE, env={k: v for k, v in os.environ.items()})
        try:
            self.assertEqual(child.stdout.readline().strip(), b"held")
            with self.assertRaises(lab.LabBusy) as raised:
                lab.acquire_lab("second")
            self.assertIn("holder", str(raised.exception))
        finally:
            child.kill()
            child.wait(10)
            child.stdout.close()
        lab.acquire_lab("after")  # released by the OS when the holder died
        self.assertEqual(os.environ.get(lab.LOCK_ENV), "1")

    def test_children_of_the_holder_do_not_take_it_again(self):
        os.environ[lab.LOCK_ENV] = "1"
        lab.acquire_lab("child")
        self.assertIsNone(lab._lock_handle)
        self.assertFalse(self.lock.exists())

    def test_only_commands_that_change_the_project_take_the_lock(self):
        with mock.patch.object(lab, "acquire_lab") as acquire, mock.patch.object(lab, "docker", return_value=""):
            lab.compose("config", "--format", "json")
            lab.compose("ps")
            self.assertFalse(acquire.called)
            lab.compose("up", "-d", "x")
            lab.compose("rm", "-sf", "x")
            self.assertEqual(acquire.call_count, 2)


if __name__ == "__main__":
    unittest.main()
