from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from cloud360 import alert_receiver, dashboard, mcp_readonly, platform
from tools import integration_audit, lab, storage_manager

ROOT = Path(__file__).resolve().parents[2]


class RegistryTests(unittest.TestCase):
    def test_registry_is_valid_and_covers_every_layer_it_declares(self):
        registry = platform.load_registry()
        layers = {module["layer"] for module in registry["modules"]}
        self.assertTrue(layers <= set(registry["layers"]))
        self.assertGreaterEqual(len(registry["modules"]), 20)
        view = platform.modules_view()
        self.assertEqual(view["environment"], "MIXED")
        self.assertEqual(sum(view["status_counts"].values()), len(registry["modules"]))
        self.assertEqual(sum(view["class_counts"].values()), len(registry["modules"]))

    def test_module_classes_never_call_emulated_or_switched_off_active(self):
        rows = {row["id"]: row for row in platform.modules_view()["modules"]}
        active = sorted(key for key, row in rows.items() if row["classification"] == "ACTIVE_REAL")
        self.assertEqual(active, sorted(key for key, row in rows.items()
                                        if "CLOUD_REAL_CONNECTED" in row["environments"]))
        for key, row in rows.items():
            if row["status"] == "EMULATOR_API":
                self.assertEqual(row["classification"], "EMULATED", key)
        self.assertEqual(rows["live_clouds"]["classification"], "OFF_AFTER_VALIDATION")
        self.assertEqual(rows["aws_real_records"]["classification"], "HISTORICAL_EVIDENCE")
        self.assertEqual(platform.module_class({"status": "LOCALLY_TESTED", "environments": ["LOCAL"],
                                                "data": "synthetic"}), "SIMULATED")

    def test_registry_rejects_unknown_status_layer_and_dependency(self):
        base = platform.read_json(platform.MODULES)
        for field, value in (("status", "WORKS_ON_MY_MACHINE"), ("layer", "magic"), ("depends_on", ["ghost"])):
            broken = json.loads(json.dumps(base))
            broken["modules"][0][field] = value
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "modules.json"
                path.write_text(json.dumps(broken), encoding="utf-8")
                with self.subTest(field=field), self.assertRaises(ValueError):
                    platform.load_registry(path)

    def test_topology_edges_reference_known_nodes(self):
        topology = platform.topology_view()
        nodes = {node["id"] for node in topology["nodes"]}
        self.assertTrue(all(edge["from"] in nodes and edge["to"] in nodes for edge in topology["edges"]))


class EvidenceViewTests(unittest.TestCase):
    def test_views_report_absent_or_tampered_evidence_without_values(self):
        self.assertEqual(platform.observability_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.aiops_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.mlops_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.loadbalancer_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.tenants_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.rag_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.chaos_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.finops_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.bi_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.market_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.credit_risk_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.de_lab_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.azure_real_summary({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.k8s_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.ci_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.aws_data_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.image_scan_view({})["state"], "NO_EVIDENCE")
        self.assertEqual(platform.drift_view({})["state"], "NO_EVIDENCE")
        ref = {"run_id": "x", "started_utc": "2026-12-03T00:00:00+00:00", "sha256": "0" * 64,
               "artifact": "_private/cloud360/evidence/pr15/missing.json"}
        self.assertEqual(platform.observability_view({"pr15": {"observability_runs": [ref]}})["state"],
                         "EVIDENCE_MISSING")
        outside = {**ref, "artifact": "_private/cloud360/evidence/pr04/x.json"}
        self.assertEqual(platform.observability_view({"pr15": {"observability_runs": [outside]}})["state"],
                         "EVIDENCE_INVALID")

    def test_indexed_observability_proof_is_readable_and_passed(self):
        view = platform.observability_view()
        if view["state"] == "EVIDENCE_MISSING":
            self.skipTest("private evidence not present in this checkout")
        self.assertEqual(view["state"], "HISTORICAL_EVIDENCE")
        self.assertEqual(view["status"], "PASS")
        self.assertEqual(view["checks"]["teardown_verified"], "PASS")


class DashboardIntegrationTests(unittest.TestCase):
    """Route-level contract: every API route the platform declares is served (200 or 503), never 404/500."""

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler)
        cls.server.allowed_hosts = set()
        Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path, host=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        connection.request("GET", path, headers={"Host": host} if host else {})
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, body

    def test_every_api_route_is_served(self):
        for route in ("/api/v1/overview", "/api/v1/catalog/services", "/api/v1/catalog/capabilities",
                      "/api/v1/inventory", "/api/v1/data/activity/gold", "/api/v1/platform/modules",
                      "/api/v1/platform/topology", "/api/v1/platform/storage", "/api/v1/observability",
                      "/api/v1/aiops/evaluation", "/api/v1/mlops/registry",
                      "/api/v1/loadbalancer", "/api/v1/tenants", "/api/v1/rag", "/api/v1/chaos", "/api/v1/finops", "/api/v1/bi",
                      "/api/v1/market", "/api/v1/credit-risk", "/api/v1/de-lab", "/api/v1/k8s", "/api/v1/ci", "/api/v1/aws/data", "/api/v1/security/images", "/api/v1/aiops/drift"):
            with self.subTest(route=route):
                status, body = self.get(route)
                self.assertIn(status, (200, 503))
                json.loads(body)

    def test_platform_routes_reject_parameters_and_metrics_are_bounded(self):
        self.assertEqual(self.get("/api/v1/platform/modules?id=../../etc")[0], 400)
        self.assertEqual(self.get("/api/v1/platform/modules", host="evil.example:1")[0], 403)
        self.get("/api/v1/platform/modules")
        status, metrics = self.get("/metrics")
        text = metrics.decode()
        self.assertEqual(status, 200)
        self.assertIn('cloud360_http_requests_total{code="2xx",route="/api/v1/platform/modules"}', text)
        self.assertNotIn("etc", text)


class McpToolTests(unittest.TestCase):
    def test_every_tool_returns_structured_content_or_a_bounded_error(self):
        for name, arguments in (("cloud360_overview", {}), ("cloud360_catalog", {}),
                                ("cloud360_inventory", {"provider": "gcp"}), ("cloud360_evidence", {"stage": "pr15"}),
                                ("cloud360_platform", {"section": "modules"}),
                                ("cloud360_platform", {"section": "topology"}),
                                ("cloud360_platform", {"section": "mlops"}),
                                ("cloud360_platform", {"section": "loadbalancer"}),
                                ("cloud360_platform", {"section": "tenants"}),
                                ("cloud360_platform", {"section": "rag"}),
                                ("cloud360_platform", {"section": "chaos"}),
                                ("cloud360_platform", {"section": "finops"}),
                                ("cloud360_platform", {"section": "bi"}),
                                ("cloud360_platform", {"section": "market"}),
                                ("cloud360_platform", {"section": "credit_risk"}),
                                ("cloud360_platform", {"section": "de_lab"}),
                                ("cloud360_platform", {"section": "k8s"}),
                                ("cloud360_platform", {"section": "ci"}),
                                ("cloud360_platform", {"section": "aws_data"}),
                                ("cloud360_platform", {"section": "images"}),
                                ("cloud360_aiops", {"section": "evaluation"}),
                                ("cloud360_aiops", {"section": "incident"}),
                                ("cloud360_aiops", {"section": "drift"})):
            with self.subTest(tool=name, arguments=arguments):
                result = mcp_readonly.call_tool({"name": name, "arguments": arguments})
                if result["isError"]:
                    self.assertEqual(json.loads(result["content"][0]["text"]), {"error": "local_evidence_unavailable"})
                else:
                    self.assertIsInstance(result["structuredContent"], dict)
        bad = mcp_readonly.call_tool({"name": "cloud360_platform", "arguments": {"section": "shell"}})
        self.assertTrue(bad["isError"])
        self.assertTrue(all(tool["annotations"]["readOnlyHint"] for tool in mcp_readonly.list_tools()))


class LabRuntimeTests(unittest.TestCase):
    def test_compose_profiles_bind_loopback_and_pin_images(self):
        text = (ROOT / "cloud360/labs/compose.yml").read_text(encoding="utf-8")
        ports = re.findall(r'"([0-9.]+):([0-9]+):([0-9]+)"', text)
        self.assertTrue(ports)
        self.assertTrue(all(host == "127.0.0.1" for host, _, _ in ports))
        images = re.findall(r"image: (\S+)", text)
        self.assertTrue(images and all(":" in image and not image.endswith(":latest") for image in images))
        for profile in lab.PROFILES:
            self.assertIn(f'profiles: ["{profile}"]', text)

    def test_staging_never_targets_the_synced_drive(self):
        with patch.dict("os.environ", {"CLOUD360_LAB_DIR": "G:/anything"}):
            with self.assertRaises(ValueError):
                lab.lab_dir()
        with patch.dict("os.environ", {"CLOUD360_LAB_DIR": str(ROOT / "x")}):
            with self.assertRaises(ValueError):
                lab.lab_dir()


class StorageManagerTests(unittest.TestCase):
    def test_remote_normalisation_strategy_and_tree_size(self):
        self.assertEqual(storage_manager.normalise_remote("git@github.com:Org/Repo.git"), "https://github.com/org/repo")
        self.assertIn("shallow", storage_manager.strategy(10))
        self.assertIn("partial", storage_manager.strategy(200))
        self.assertIn("reference only", storage_manager.strategy(5000))
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.bin").write_bytes(b"x" * 1000)
            self.assertEqual(storage_manager.tree_size(folder), (1000, True))

    def test_plan_clone_reuses_existing_clone_without_network(self):
        existing = [("jarvis_pool", Path("F:/Jarvis/repos/floci"), "https://github.com/floci-io/floci")]
        with patch.object(storage_manager, "clone_dirs", return_value=existing), \
             patch.object(storage_manager, "github_metadata", side_effect=AssertionError("no network")):
            row = storage_manager.plan_clone(["floci-io/floci"])[0]
        self.assertTrue(row["decision"].startswith("REUSE"))
        with self.assertRaises(ValueError):
            storage_manager.plan_clone(["../../etc"])


class AlertReceiverTests(unittest.TestCase):
    def test_webhook_keeps_bounded_fields(self):
        event = alert_receiver.normalise({"status": "firing", "alerts": [
            {"status": "firing", "labels": {"alertname": "A", "service": "s", "customer": "secret"},
             "annotations": {"summary": "x", "description": "free text"}}]})
        self.assertEqual(event["alerts"][0]["labels"], {"alertname": "A", "service": "s"})
        with self.assertRaises(ValueError):
            alert_receiver.normalise({"alerts": "nope"})


class GlobalIntegrationAuditTests(unittest.TestCase):
    def test_no_broken_wiring_in_the_platform(self):
        result = integration_audit.audit()
        self.assertEqual(result["broken"], [], result["broken"])
        self.assertEqual(result["unregistered_mcp_tools"], [])

    def test_justified_gaps_carry_a_reason_and_none_is_stale(self):
        result = integration_audit.audit()
        self.assertEqual(result["stale_justifications"], [])
        for gap in result["justified_gaps"]:
            self.assertGreaterEqual(len(gap["reason"]), integration_audit.MIN_JUSTIFICATION, gap)
        states = {row["id"]: row["checks"] for row in result["modules"]}
        self.assertTrue(all(states[g["module"]][g["check"]] == "JUSTIFIED" for g in result["justified_gaps"]))

    def synthetic(self, **module):
        base = {"id": "m", "layer": "data_integration", "status": "LOCALLY_TESTED", "code": [], "tests": [],
                "api": [], "mcp_tools": [], "evidence": [], "capabilities": ["X"], "metrics": []}
        registry = {"modules": [{**base, **module}]}
        with patch.object(integration_audit.platform, "load_registry", return_value=registry):
            return integration_audit.audit()

    def test_justification_never_passes_and_short_reasons_do_not_count(self):
        result = self.synthetic(gap_justifications={"api": "x" * 40, "tests": "curto"})
        checks = result["modules"][0]["checks"]
        self.assertEqual((checks["api"], checks["tests"]), ("JUSTIFIED", "GAP"))
        self.assertIn({"module": "m", "check": "tests"}, result["gaps"])

    def test_justification_cannot_hide_broken_wiring_and_is_reported_stale(self):
        result = self.synthetic(api=["/nao/existe"], gap_justifications={"api": "y" * 40})
        self.assertEqual(result["modules"][0]["checks"]["api"], "BROKEN")
        self.assertEqual(result["summary"]["verdict"], "BROKEN_WIRING")
        self.assertEqual(result["stale_justifications"], [{"module": "m", "check": "api", "state": "BROKEN"}])

    def test_all_gaps_justified_leaves_no_open_gap(self):
        reasons = {name: "z" * 40 for name in ("tests", "api", "mcp_ready", "evidence", "observability")}
        result = self.synthetic(gap_justifications=reasons)
        self.assertEqual((result["summary"]["gaps"], result["summary"]["justified_gaps"]), (0, 5))

    def test_verdict_order(self):
        v = integration_audit.verdict
        self.assertEqual(v([1], [], [], [], []), "BROKEN_WIRING")
        self.assertEqual(v([], [], [], [1], [1]), "INTEGRATED_WITH_GAPS")  # a stale reason reopens the verdict
        self.assertEqual(v([], [1], [], [], [1]), "INTEGRATED_WITH_GAPS")
        self.assertEqual(v([], [], [], [], [1]), "INTEGRATED_WITH_JUSTIFIED_GAPS")
        self.assertEqual(v([], [], [], [], []), "INTEGRATED")


if __name__ == "__main__":
    unittest.main()
