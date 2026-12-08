from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from cloud360 import clouds, dashboard, mcp_readonly

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def live(provider="aws", target="floci", **extra):
    return {"provider": provider, "target": target, "service": "Lambda + HTTP API", "region": "us-east-1",
            "status": "running", "since_utc": "2026-12-08T11:00:00+00:00", "expires_at": "2026-12-09",
            "run_id": f"cloud360-deploy-{provider}-{target}-up-abc", "endpoint": "https://x.example/v1/predict",
            "resources": ["a", "b", "c"], "latency_ms": {"p50": 12}, "teardown": "py -3.10 -B -m x --action down",
            **extra}


class CloudsViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.live, self.evidence = base / "live", base / "evidence"
        self.live.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, data):
        (self.live / name).write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")

    def view(self, account=None, **kwargs):
        return clouds.view(account, accounts_path=clouds.EXAMPLE, live=self.live, evidence=self.evidence,
                           now=kwargs.get("now", NOW))

    def test_nothing_running_is_a_clear_state(self):
        result = self.view()
        self.assertEqual(result["state"], "NO_LIVE_STACKS")
        self.assertEqual(set(result["providers"]), {"aws", "gcp", "azure", "oci"})
        self.assertTrue(all(row["state"] == "OFF" for p in result["providers"].values() for row in p["accounts"]))

    def test_running_stack_is_attached_to_its_account(self):
        self.put("aws-floci.json", live())
        result = self.view()
        self.assertEqual(result["state"], "LIVE_STACKS")
        self.assertEqual(result["summary"]["running_emulator"], 1)
        self.assertEqual(result["summary"]["running_real"], 0)
        floci = next(r for r in result["providers"]["aws"]["accounts"] if r["id"] == "aws-floci")
        self.assertEqual(floci["state"], "RUNNING")
        self.assertEqual(floci["live"]["resources"], 3)
        self.assertEqual(floci["live"]["age_minutes"], 60)

    def test_expired_stack_is_flagged(self):
        self.put("aws-aws.json", live(target="aws", expires_at="2026-12-07"))
        result = self.view()
        real = next(r for r in result["providers"]["aws"]["accounts"] if r["id"] == "aws-lab")
        self.assertEqual(real["state"], "EXPIRED")
        self.assertEqual(result["summary"]["expired"], 1)
        self.assertEqual(result["summary"]["running_real"], 1)

    def test_invalid_files_are_listed_without_content(self):
        self.put("aws-floci.json", live(target="aws"))  # target does not match the file name
        self.put("gcp-gcp.json", "{not json")
        self.put("evil-x.json", live())
        result = self.view()
        self.assertEqual(result["summary"]["invalid"], 3)
        self.assertTrue(all("endpoint" not in row for row in result["invalid"]))
        self.assertEqual(result["state"], "NO_LIVE_STACKS")

    def test_secrets_are_dropped_and_ids_masked(self):
        self.put("azure-azure.json", live("azure", "azure", function_key="s3cr3t",
                                          endpoint="https://app.azurewebsites.net/api/v1/predict?sub=1234abcd-0000-1111-2222-333344445555",
                                          api_id="arn:aws:lambda:us-east-1:123456789012:function:x"))
        text = json.dumps(self.view())
        self.assertNotIn("s3cr3t", text)
        self.assertNotIn("123456789012", text)
        self.assertNotIn("1234abcd-0000-1111-2222-333344445555", text)
        self.assertIn("********9012", text)

    def test_account_filter_and_unknown_account(self):
        self.put("aws-floci.json", live())
        self.put("gcp-gcp.json", live("gcp", "gcp"))
        result = self.view("gcp-lab")
        self.assertEqual(list(result["providers"]), ["gcp"])
        self.assertEqual(result["providers"]["gcp"]["accounts"][0]["state"], "RUNNING")
        with self.assertRaises(ValueError):
            self.view("does-not-exist")

    def test_latest_proof_per_target(self):
        folder = self.evidence / "deploy_aws"
        folder.mkdir(parents=True)
        for name, finished, status in (("old", "2026-12-07T00:00:00+00:00", "FAIL"),
                                       ("new", "2026-12-08T00:00:00+00:00", "PASS")):
            (folder / f"{name}.json").write_text(json.dumps({
                "run_id": f"cloud360-deploy-aws-floci-{name}", "status": status, "finished_utc": finished,
                "checks": [{"name": "a", "status": "PASS"}, {"name": "b", "status": status}]}), encoding="utf-8")
        floci = next(r for r in self.view()["providers"]["aws"]["accounts"] if r["id"] == "aws-floci")
        self.assertEqual(floci["latest_proof"]["status"], "PASS")
        self.assertEqual((floci["latest_proof"]["passed"], floci["latest_proof"]["total"]), (2, 2))


class AccountsFileTests(unittest.TestCase):
    def write(self, accounts):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump({"accounts": accounts}, handle)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def test_example_has_every_provider_and_no_real_ids(self):
        accounts = clouds.load_accounts(clouds.EXAMPLE)["accounts"]
        self.assertEqual({row["provider"] for row in accounts}, {"aws", "gcp", "azure", "oci"})
        raw = clouds.EXAMPLE.read_text(encoding="utf-8")
        self.assertIsNone(clouds.ACCOUNT_ID.search(raw))
        self.assertIsNone(clouds.GUID.search(raw))

    def test_secret_like_fields_are_refused(self):
        path = self.write([{"id": "a1", "provider": "aws", "mode": "real", "target": "aws", "access_key": "x"}])
        with self.assertRaises(ValueError):
            clouds.load_accounts(path)

    def test_bad_provider_mode_or_duplicate_is_refused(self):
        good = {"id": "a1", "provider": "aws", "mode": "real", "target": "aws"}
        for rows in ([{**good, "provider": "ibm"}], [{**good, "mode": "prod"}], [good, good]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                clouds.load_accounts(self.write(rows))


class WiringTests(unittest.TestCase):
    def test_route_and_mcp_section_exist(self):
        self.assertIn("/api/v1/clouds", dashboard.API_ROUTES)
        view = dashboard.api_view("/api/v1/clouds", "")
        self.assertIn(view["state"], ("LIVE_STACKS", "NO_LIVE_STACKS"))
        with self.assertRaises(ValueError):
            dashboard.api_view("/api/v1/clouds", "account=nope")
        with self.assertRaises(ValueError):
            dashboard.api_view("/api/v1/clouds", "provider=aws")
        result = mcp_readonly.call_tool({"name": "cloud360_platform", "arguments": {"section": "clouds"}})
        self.assertFalse(result["isError"])


if __name__ == "__main__":
    unittest.main()
