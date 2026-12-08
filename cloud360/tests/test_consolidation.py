"""Final consolidation (2026-12-08): catalog v2 import, multicloud sweep classification and coverage justification."""

import unittest
from unittest import mock

from cloud360 import catalog, coverage
from cloud360 import floci_multicloud_sweep as multicloud


def row(provider, group, **extra):
    return {"id": f"{provider}.{group}", "provider": provider, "equivalence_group": group,
            "service_name": f"{provider} {group}", "category": "compute", "priority": 1, **extra}


def v2_rows(**extra):
    return [row(p, f"g{i:02d}", **extra) for i in range(58) for p in catalog.PROVIDERS]


class CatalogV2Tests(unittest.TestCase):
    def test_v2_annotations_are_carried_without_touching_proof(self):
        rows = v2_rows(market_relevance_tier="P0", upstream_floci_claim="upstream_docs_declares",
                       floci_operation_smoke="NOT_RUN")
        services = catalog.normalize_services(rows)
        first = services["aws.g00"]
        self.assertEqual(first["market_relevance_tier"], "P0")
        self.assertEqual(first["upstream_floci_claim"], "upstream_docs_declares")
        self.assertNotIn("floci_operation_smoke", first)  # research fields outside the reviewed list stay out
        self.assertNotIn("proof_level", first)

    def test_unknown_annotation_value_is_rejected(self):
        with self.assertRaises(ValueError):
            catalog.normalize_services(v2_rows(market_relevance_tier="P9"))

    def test_v1_rows_still_import_without_annotations(self):
        self.assertNotIn("market_relevance_tier", catalog.normalize_services(v2_rows())["oci.g57"])


class SubstituteTests(unittest.TestCase):
    def proofs(self, service_name):
        index = {"floci_sweep_2026_12_08": {"status": "PASS", "runs": [
            {"run_id": "cloud360-floci-sweep-aaaaaaaaaaaa", "status": "PASS", "finished_utc": "2026-12-08T10:00:00",
             "artifact": "_private/cloud360/evidence/floci_sweep/x.json", "sha256": "0" * 64}]}}
        raw = {"services": {"aws.configuration-policy": {"level": "CONTROL_PLANE", "service": service_name}}}
        with mock.patch.object(catalog, "read_json", return_value=raw):
            return catalog.extended_proofs(index, {"aws.configuration-policy": {}})

    def test_legacy_ssm_row_never_credits_aws_config(self):
        self.assertEqual(self.proofs("SSM Parameter Store (no AWS Config)"), {})

    def test_real_aws_config_cycle_is_credited(self):
        rows = self.proofs("AWS Config")["aws.configuration-policy"]
        self.assertEqual(rows[0]["level"], "EMULATOR_CONTROL_PLANE")


class MulticloudClassificationTests(unittest.TestCase):
    def run_cycle(self, cycle, data_plane=True):
        sweep = multicloud.Sweep(("azure",))
        http = mock.Mock(calls=0)
        sweep.service("azure.x", "X", cycle, data_plane, http)
        return sweep.services["azure.x"]

    def test_first_call_404_means_unsupported(self):
        def cycle(_):
            raise multicloud.HttpError(404, "not found", "/x", first=True)
        self.assertEqual(self.run_cycle(cycle)["level"], "UNSUPPORTED")

    def test_later_404_means_the_cycle_broke(self):
        def cycle(_):
            raise multicloud.HttpError(404, "Resource not found", "/x/y", first=False)
        self.assertEqual(self.run_cycle(cycle)["level"], "FAILED")

    def test_docker_dependency_is_a_lab_limit_not_a_failure(self):
        def cycle(_):
            raise multicloud.HttpError(500, '{"error":"ContainerStartFailed"}', "/x", first=False)
        result = self.run_cycle(cycle)
        self.assertEqual((result["level"], result["error_code"]), ("UNSUPPORTED", "NEEDS_DOCKER"))

    def test_control_only_downgrades_a_data_plane_cycle(self):
        result = self.run_cycle(lambda _: {"_control_only": True, "dispatched": False})
        self.assertEqual(result["level"], "CONTROL_PLANE")
        self.assertNotIn("_control_only", result)

    def test_assertion_is_a_failure(self):
        def cycle(_):
            raise AssertionError("value differs")
        self.assertEqual(self.run_cycle(cycle)["level"], "FAILED")

    def test_http_session_stays_on_the_loopback_origin(self):
        http = multicloud.Http(1)
        for path in ("http://example.com/x", "x", "//example.com/x"):
            with self.assertRaises(ValueError):
                http("GET", path)
        http.session.close()

    def test_endpoint_urls_are_reduced_to_their_path(self):
        self.assertEqual(multicloud.local_path("http://localhost:4599/20180608/vaults?x=1"), "/20180608/vaults?x=1")


class CoverageTests(unittest.TestCase):
    def test_every_justification_names_a_known_category(self):
        for key, (category, text) in {**coverage.SERVICES, **coverage.GROUPS}.items():
            self.assertIn(category, coverage.CATEGORIES, key)
            self.assertTrue(text.strip(), key)

    def test_service_reasons_point_to_catalog_ids(self):
        for key in coverage.SERVICES:
            provider, group = key.split(".", 1)
            self.assertIn(provider, catalog.PROVIDERS)
            self.assertRegex(group, r"^[a-z0-9-]+$")

    def test_imported_catalog_has_no_missing_or_stale_justification(self):
        try:
            data = coverage.report()
        except FileNotFoundError:
            self.skipTest("catalog v2 not imported on this machine")
        self.assertEqual(data["missing_justification"], [])
        self.assertEqual(data["stale_justification"], [])
        self.assertEqual(data["proven"] + data["unproven"], data["services"])


if __name__ == "__main__":
    unittest.main()


class CoverageViewTests(unittest.TestCase):
    def test_view_refuses_a_catalog_whose_hash_differs(self):
        from cloud360 import platform
        view = platform.coverage_view({"catalog_v2": {"sha256": "0" * 64}})
        self.assertIn(view["state"], ("EVIDENCE_INVALID", "EVIDENCE_MISSING"))

    def test_view_without_registration_has_no_evidence(self):
        from cloud360 import platform
        self.assertEqual(platform.coverage_view({})["state"], "NO_EVIDENCE")

    def test_route_and_mcp_section_are_wired(self):
        from cloud360 import dashboard, mcp_readonly
        self.assertIn("/api/v1/platform/coverage", dashboard.PLATFORM_ROUTES)
        schema = mcp_readonly.TOOLS["cloud360_platform"][2]["section"]
        self.assertIn("coverage", schema["enum"])
