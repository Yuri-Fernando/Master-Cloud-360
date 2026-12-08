"""Historical AWS records (aws_real_records): masking and snapshot choice, offline, without any cloud call."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tools import real_inventory, real_snapshot

SAMPLE = ("arn:aws:iam::123456789012:role/x AROAABCDEFGHIJKLMNOP dono@exemplo.com.br "
          "ip 54.12.3.4 interno 10.0.1.5")


class MaskTests(unittest.TestCase):
    def test_account_iam_id_email_and_public_ip_are_masked(self):
        for mask in (real_inventory.mask, real_snapshot.mask):
            out = mask(SAMPLE)
            for secret in ("123456789012", "AROAABCDEFGHIJKLMNOP", "dono@exemplo.com.br", "54.12.3.4"):
                self.assertNotIn(secret, out, mask.__module__)
            for label in ("<conta>", "<id-iam>", "<email>", "<ip-publico>"):
                self.assertIn(label, out)
            self.assertIn("10.0.1.5", out)  # private VPC address is kept: it identifies the subnet, not the owner

    def test_both_tools_mask_the_same_way(self):
        self.assertEqual(real_inventory.mask(SAMPLE), real_snapshot.mask(SAMPLE))

    def test_sensitive_attributes_are_never_in_the_whitelist(self):
        self.assertFalse([key for key in real_inventory.KEEP if real_inventory.SENSITIVE.search(key)])


class SnapshotTests(unittest.TestCase):
    def state(self, managed):
        return {"resources": [{"mode": "managed", "instances": [{}]} for _ in range(managed)]
                + [{"mode": "data", "instances": [{}, {}, {}]}]}

    def test_backup_from_before_destroy_wins_when_it_has_more_resources(self):
        with TemporaryDirectory() as folder, mock.patch.object(real_inventory, "STATE", Path(folder)):
            (Path(folder) / "s.tfstate").write_text(json.dumps(self.state(0)), encoding="utf-8")
            (Path(folder) / "s.tfstate.backup").write_text(json.dumps(self.state(4)), encoding="utf-8")
            data, source = real_inventory.snapshot("s")
        self.assertEqual(source, "s.tfstate.backup")
        self.assertEqual(len([r for r in data["resources"] if r["mode"] == "managed"]), 4)

    def test_missing_stack_gives_an_empty_record(self):
        with TemporaryDirectory() as folder, mock.patch.object(real_inventory, "STATE", Path(folder)):
            self.assertEqual(real_inventory.snapshot("absent"), ({"resources": []}, ""))

    def test_long_values_are_truncated(self):
        self.assertEqual(len(real_inventory.compact("x" * 500)), 118)
        self.assertEqual(real_inventory.compact({"a": 1}), '{"a":1}')


if __name__ == "__main__":
    unittest.main()
