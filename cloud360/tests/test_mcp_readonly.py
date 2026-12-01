import unittest
from unittest.mock import patch

from cloud360 import mcp_readonly as mcp


class MCPTests(unittest.TestCase):
    def test_inventory_reports_counts_without_resource_fields(self):
        source = {"runs": [{"provider": "gcp", "artifact": "private/source.json",
                            "observations": [{"kind": "gcs.bucket", "resources": [{"id": "private-id"}],
                                              "added": 1, "removed": 0, "status": "OBSERVED"}]}]}
        with patch.object(mcp, "read_view", return_value=source):
            result = mcp.inventory("gcp")["runs"][0]
        self.assertNotIn("artifact", result)
        self.assertEqual(result["observations"],
                         [{"kind": "gcs.bucket", "count": 1, "added": 1, "removed": 0, "status": "OBSERVED"}])

    def test_evidence_only_projects_reviewable_fields(self):
        index = {"pr10": {"status": "PASS", "source_commit": "a" * 40,
                         "proof": {"artifact": "private/report.json"},
                         "checks": {"valid": "PASS", "unsafe": "unstructured", "../path": "PASS"}}}
        with patch.object(mcp.dashboard.catalog, "read_json", return_value=index):
            self.assertEqual(mcp.evidence("pr10"), {"stage": "pr10", "state": "INDEXED",
                             "status": "PASS", "source_commit": "a" * 40, "checks": {"valid": "PASS"}})

    def test_invalid_arguments_never_read_the_workspace(self):
        with patch.object(mcp, "read_view") as view:
            for args in ({"page": True}, {"page": 1001}, {"provider": ["gcp"]}, {"filename": "private.json"}):
                with self.subTest(args=args):
                    self.assertTrue(mcp.call_tool({"name": "cloud360_catalog", "arguments": args})["isError"])
            view.assert_not_called()

    def test_only_initialized_sessions_may_call_tools(self):
        session = mcp.Session()
        call = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
        self.assertEqual(session.handle(call)["error"]["code"], -32002)
        init = {"jsonrpc": "2.0", "id": 2, "method": "initialize",
                "params": {"protocolVersion": mcp.PROTOCOL, "capabilities": {}, "clientInfo": {}}}
        self.assertIn("result", session.handle(init))
        self.assertEqual(session.handle(call)["error"]["code"], -32002)
        self.assertIsNone(session.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertIn("result", session.handle(call))
