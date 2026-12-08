"""Supply chain review (REAUDITORIA §8): license families, SBOM summary and runtime hardening rules. Offline."""

import unittest

from cloud360 import supply_chain as sc


class LicenseClassTests(unittest.TestCase):
    def test_families(self):
        cases = {"MIT": "permissive", "Apache-2.0": "permissive", "BSD-3-Clause": "permissive",
                 "LGPL-2.1-only": "weak_copyleft", "MPL-2.0": "weak_copyleft", "GPL-2.0-only": "strong_copyleft",
                 "AGPL-3.0-only": "network_copyleft", "SSPL-1.0": "network_copyleft", "": "unknown",
                 "NOASSERTION": "unknown", "Proprietária": "unknown"}
        for text, family in cases.items():
            self.assertEqual(sc.license_class(text), family, text)

    def test_or_expression_reports_the_most_restrictive_side(self):
        self.assertEqual(sc.license_class("MIT OR GPL-2.0-or-later"), "strong_copyleft")
        self.assertEqual(sc.license_class("LGPL-2.1-or-later"), "weak_copyleft")  # LGPL is not GPL

    def test_sbom_summary_counts_and_flags(self):
        bom = {"components": [
            {"name": "a", "licenses": [{"license": {"id": "MIT"}}]},
            {"name": "b", "version": "1", "licenses": [{"license": {"id": "AGPL-3.0-only"}}]},
            {"name": "c"},
            {"name": "d", "licenses": [{"expression": "MIT OR LGPL-2.1-only"}]}]}
        summary = sc.sbom_summary(bom)
        self.assertEqual(summary["components"], 4)
        self.assertEqual(summary["license_classes"], {"permissive": 1, "network_copyleft": 1, "unknown": 1,
                                                      "weak_copyleft": 1})
        self.assertEqual(summary["network_copyleft_components"], ["b 1 (AGPL-3.0-only)"])


COMPOSE = """
services:
  good:
    image: x:1
    read_only: true
    user: "65534:65534"
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 64m
    cpus: 0.5
    pids_limit: 32
    ports: ["127.0.0.1:9000:9000"]
  bad:
    image: y:1
    privileged: true
    network_mode: host
    ports: ["9001:9001"]
    volumes: ["/var/run/docker.sock:/var/run/docker.sock"]
    security_opt: ["no-new-privileges:false"]
  baked:
    image: z:1
"""


class RuntimeReviewTests(unittest.TestCase):
    def test_fully_hardened_service_has_nothing_missing(self):
        rows, _ = sc.runtime_review(COMPOSE)
        good = [r for r in rows if r["service"] == "good"][0]
        self.assertEqual(good["missing"], [])
        self.assertEqual(good["user_source"], "compose")

    def test_dangerous_settings_are_detected(self):
        rows, _ = sc.runtime_review(COMPOSE)
        bad = [r for r in rows if r["service"] == "bad"][0]
        for key in ("not_privileged", "no_host_network", "no_docker_socket", "ports_loopback_only",
                    "no_new_privileges", "read_only", "cap_drop_all"):
            self.assertIn(key, bad["missing"])

    def test_user_baked_in_the_image_is_used_and_labelled(self):
        users = {"z:1": "472", "y:1": ""}
        rows, _ = sc.runtime_review(COMPOSE, users.get)
        by = {r["service"]: r for r in rows}
        self.assertTrue(by["baked"]["checks"]["non_root_user"])
        self.assertEqual(by["baked"]["user_source"], "image USER 472")
        self.assertFalse(by["bad"]["checks"]["non_root_user"])  # empty USER means root
        self.assertIn("non_root_user", by["bad"]["missing"])


if __name__ == "__main__":
    unittest.main()
