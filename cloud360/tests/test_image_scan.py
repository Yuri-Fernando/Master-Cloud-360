import unittest

from cloud360 import image_scan


class ImageScanTests(unittest.TestCase):
    def test_lab_images_are_unique_and_keep_the_digest_pin(self):
        text = "services:\n  a:\n    image: x/y:1\n  b:\n    image: 'x/y:1'\n  c:\n    image: r/k3s:v1@sha256:ab\n"
        self.assertEqual(image_scan.lab_images(text), ["r/k3s:v1@sha256:ab", "x/y:1"])
        self.assertEqual(image_scan.local_ref("r/k3s:v1@sha256:ab"), "r/k3s:v1")

    def test_every_compose_image_is_pinned_by_version(self):
        images = image_scan.lab_images(image_scan.COMPOSE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(images), 10)
        for image in images:
            tag = image_scan.local_ref(image).rsplit(":", 1)
            self.assertEqual(len(tag), 2, image)
            self.assertNotIn(tag[1], ("latest", ""), image)

    def test_summary_deduplicates_and_counts_fixable_findings(self):
        vuln = {"VulnerabilityID": "CVE-1", "PkgName": "openssl", "InstalledVersion": "1", "FixedVersion": "2",
                "Severity": "CRITICAL"}
        report = {"Metadata": {"OS": {"Family": "debian", "Name": "12.1", "EOSL": False}},
                  "Results": [{"Vulnerabilities": [vuln, dict(vuln)]},
                              {"Vulnerabilities": [{"VulnerabilityID": "CVE-2", "PkgName": "z", "InstalledVersion": "1",
                                                    "Severity": "HIGH"}]}]}
        summary = image_scan.summarize(report)
        self.assertEqual(summary["counts"]["CRITICAL"], 1)
        self.assertEqual(summary["counts"]["HIGH"], 1)
        self.assertEqual(summary["fixable"]["HIGH"], 0)
        self.assertEqual(summary["critical_fixable"], ["CVE-1 openssl 1 -> 2"])
        self.assertIn("CRITICAL", image_scan.recommendation(summary))

    def test_end_of_support_os_is_recommended_first(self):
        summary = image_scan.summarize({"Metadata": {"OS": {"Family": "alpine", "Name": "3.1", "EOSL": True}}})
        self.assertTrue(summary["eosl"])
        self.assertIn("end of support", image_scan.recommendation(summary))
        self.assertEqual(image_scan.recommendation(image_scan.summarize({})), "no fixable CRITICAL or HIGH finding")
        self.assertEqual(image_scan.summarize({})["os"], "no OS package database (static binaries)")


if __name__ == "__main__":
    unittest.main()
