import io
import json
import unittest
from unittest.mock import patch
import zipfile

from cloud360 import azure_deploy_proof as deploy

TENANT = "11111111-2222-3333-4444-555555555555"
SUB = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class GateTests(unittest.TestCase):
    def test_real_target_needs_the_explicit_flag(self):
        with patch.object(deploy, "Proof") as proof, self.assertRaises(SystemExit) as stop:
            deploy.main(["--target", "azure", "--tenant", TENANT, "--subscription", SUB])
        self.assertEqual(stop.exception.code, 2)
        proof.assert_not_called()

    def test_real_target_needs_tenant_and_subscription_guids(self):
        for extra in ([], ["--tenant", TENANT], ["--tenant", "nope", "--subscription", SUB],
                      ["--tenant", TENANT, "--subscription", "123"]):
            with self.subTest(extra=extra), patch.object(deploy, "Proof") as proof, \
                    self.assertRaises(SystemExit) as stop:
                deploy.main(["--target", "azure", deploy.FLAG, *extra])
            self.assertEqual(stop.exception.code, 2)
            proof.assert_not_called()

    def test_default_target_is_local(self):
        with patch.object(deploy, "Proof") as proof:
            proof.return_value.execute.return_value = {"status": "PASS"}
            self.assertEqual(deploy.main([]), 0)
        proof.assert_called_once_with("local", None, None, "full")


class TenantPinTests(unittest.TestCase):
    def test_only_the_expected_tenant_and_subscription_pass(self):
        good = {"tenantId": TENANT.upper(), "id": SUB, "state": "Enabled"}
        self.assertTrue(deploy.account_matches(good, TENANT, SUB)[0])
        for account in (None, {**good, "tenantId": "99999999-2222-3333-4444-555555555555"},
                        {**good, "id": "ffffffff-bbbb-cccc-dddd-eeeeeeeeeeee"}, {**good, "state": "Disabled"}):
            with self.subTest(account=account):
                self.assertFalse(deploy.account_matches(account, TENANT, SUB)[0])

    def test_wrong_directory_creates_nothing(self):
        proof = deploy.Proof("azure", TENANT, SUB, "up")
        calls = []

        def fake(*args, timeout=900):
            calls.append(args)
            out = json.dumps({"tenantId": "99999999-0000-0000-0000-000000000000", "id": SUB, "state": "Enabled"})
            return type("R", (), {"returncode": 0, "stdout": out, "stderr": ""})()

        with patch.object(proof, "a", side_effect=fake), patch.object(proof.rec, "finish", return_value={"status": "FAIL"}):
            proof.execute()
        self.assertEqual([c[:2] for c in calls], [("account", "show")])
        self.assertEqual(proof.rec.checks[-1]["status"], "FAIL")
        self.assertEqual(proof.rec.facts["tenant"], TENANT[:4] + "***")


class KitTests(unittest.TestCase):
    def test_package_is_deterministic_and_has_the_five_files(self):
        first, second = deploy.package_zip(), deploy.package_zip()
        self.assertEqual(first, second)
        names = sorted(zipfile.ZipFile(io.BytesIO(first)).namelist())
        self.assertEqual(names, ["adapters.py", "function_app.py", "host.json", "requirements.txt", "scoring_core.py"])

    def test_function_app_is_consumption_without_app_insights(self):
        joined = " ".join(deploy.functionapp_command("app", "st", SUB, "2026-12-09"))
        for flag in ("--consumption-plan-location eastus", "--disable-app-insights true", "--runtime python",
                     "--runtime-version 3.11", "--os-type Linux", f"--subscription {SUB}", "expires-at=2026-12-09"):
            self.assertIn(flag, joined)

    def test_storage_is_private_and_tls12(self):
        joined = " ".join(deploy.storage_command("c360labxxxxxx", SUB, "2026-12-09"))
        for flag in ("--min-tls-version TLS1_2", "--allow-blob-public-access false", "--https-only true",
                     "--sku Standard_LRS", f"--subscription {SUB}"):
            self.assertIn(flag, joined)

    def test_function_requires_a_key_and_routes_get_to_the_core(self):
        text = (deploy.FUNCTION / "function_app.py").read_text(encoding="utf-8")
        self.assertIn("http_auth_level=func.AuthLevel.FUNCTION", text)
        self.assertIn('methods=["POST", "GET"]', text)
        host = json.loads((deploy.FUNCTION / "host.json").read_text(encoding="utf-8"))
        self.assertEqual(host["functionTimeout"], "00:00:10")
        self.assertEqual((deploy.FUNCTION / "requirements.txt").read_text(encoding="utf-8").split(),
                         ["azure-functions==1.20.0"])


if __name__ == "__main__":
    unittest.main()
