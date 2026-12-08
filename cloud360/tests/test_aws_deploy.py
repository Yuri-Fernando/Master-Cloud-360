from pathlib import Path
import re
import unittest
from unittest.mock import patch

from cloud360 import aws_deploy_proof as deploy

KIT = Path(__file__).resolve().parents[1] / "iac/serverless_aws"


def text(*parts):
    return (KIT.joinpath(*parts)).read_text(encoding="utf-8")


class GateTests(unittest.TestCase):
    def test_real_target_needs_the_explicit_flag(self):
        with patch.object(deploy, "Proof") as proof, self.assertRaises(SystemExit) as stop:
            deploy.main(["--target", "aws", "--profile", "p", "--account-id", "123456789012"])
        self.assertEqual(stop.exception.code, 2)
        proof.assert_not_called()

    def test_real_target_needs_profile_and_a_12_digit_account(self):
        for argv in (["--target", "aws", deploy.FLAG],
                     ["--target", "aws", deploy.FLAG, "--profile", "p", "--account-id", "12345"]):
            with patch.object(deploy, "Proof") as proof, self.assertRaises(SystemExit) as stop:
                deploy.main(argv)
            self.assertEqual(stop.exception.code, 2)
            proof.assert_not_called()

    def test_default_target_is_the_emulator(self):
        with patch.object(deploy, "Proof") as proof:
            proof.return_value.execute.return_value = {"status": "PASS"}
            self.assertEqual(deploy.main([]), 0)
        proof.assert_called_once_with("floci", None, None, "full")

    def test_emulator_environment_carries_no_aws_configuration(self):
        with patch.dict("os.environ", {"AWS_PROFILE": "real", "AWS_ACCESS_KEY_ID": "x", "TF_VAR_x": "y"}):
            env = deploy.tf_env(Path("D:/tmp/run"), "floci")
        self.assertNotIn("AWS_PROFILE", env)
        self.assertNotIn("AWS_ACCESS_KEY_ID", env)
        self.assertNotIn("TF_VAR_x", env)
        self.assertTrue(env["AWS_CONFIG_FILE"].endswith("no-aws-config"))


class KitTests(unittest.TestCase):
    def test_floci_root_is_fail_closed_to_loopback(self):
        root = text("floci", "main.tf")
        self.assertIn('access_key                  = "test"', root)
        self.assertIn("127[.]0[.]0[.]1|localhost", root)
        self.assertNotIn("profile", root)

    def test_real_root_pins_the_account_and_has_no_endpoint_override(self):
        root = text("aws", "main.tf")
        self.assertIn("allowed_account_ids = [var.account_id]", root)
        self.assertNotIn("endpoints", root)
        self.assertNotRegex(root, r"[0-9]{12}")  # no account id committed

    def test_module_creates_only_serverless_free_tier_resources(self):
        module = text("module", "main.tf")
        types = set(re.findall(r'^resource "([a-z0-9_]+)"', module, re.M))
        self.assertEqual(types, {"aws_iam_role", "aws_iam_role_policy", "aws_cloudwatch_log_group",
                                 "aws_lambda_function", "aws_lambda_alias", "aws_apigatewayv2_api",
                                 "aws_apigatewayv2_integration", "aws_apigatewayv2_route",
                                 "aws_apigatewayv2_stage", "aws_lambda_permission"})

    def test_module_limits_cost_and_retention(self):
        module, variables = text("module", "main.tf"), text("module", "variables.tf")
        self.assertIn("throttling_rate_limit", module)
        self.assertIn("retention_in_days = var.log_retention_days", module)
        self.assertIn("contains([1, 3], var.log_retention_days)", variables)
        self.assertIn("ExpiresAt = var.expires_at", module)
        self.assertNotIn('"*"', module)  # no wildcard IAM action or resource


if __name__ == "__main__":
    unittest.main()
