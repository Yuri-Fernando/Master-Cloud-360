import unittest
from unittest.mock import patch

from cloud360 import deploy_common, gcp_deploy_proof as deploy


class GateTests(unittest.TestCase):
    def test_real_target_needs_the_explicit_flag(self):
        with patch.object(deploy, "Proof") as proof, self.assertRaises(SystemExit) as stop:
            deploy.main(["--target", "gcp", "--project", "cloud360-lab"])
        self.assertEqual(stop.exception.code, 2)
        proof.assert_not_called()

    def test_real_target_needs_a_valid_project_id(self):
        for project in (None, "X", "Bad_Project", "a" * 40, "ends-with-"):
            argv = ["--target", "gcp", deploy.FLAG] + (["--project", project] if project else [])
            with self.subTest(project=project), patch.object(deploy, "Proof") as proof, \
                    self.assertRaises(SystemExit) as stop:
                deploy.main(argv)
            self.assertEqual(stop.exception.code, 2)
            proof.assert_not_called()

    def test_default_target_is_the_local_container(self):
        with patch.object(deploy, "Proof") as proof:
            proof.return_value.execute.return_value = {"status": "PASS"}
            self.assertEqual(deploy.main([]), 0)
        proof.assert_called_once_with("local", None, "full")


class KitTests(unittest.TestCase):
    def test_dockerfile_is_slim_and_non_root(self):
        text = deploy.DOCKERFILE.read_text(encoding="utf-8")
        self.assertIn("FROM python:3.10-slim", text)
        self.assertIn("USER 65534:65534", text)
        self.assertIn("COPY scoring_core.py adapters.py /app/", text)

    def test_deploy_is_private_scales_to_zero_and_caps_instances(self):
        command = deploy.deploy_command("img", "cloud360-lab", "2026-12-09")
        joined = " ".join(command)
        for flag in ("--no-allow-unauthenticated", "--min-instances 0", "--max-instances 1", "--project cloud360-lab",
                     "--region us-central1", "expires-at=2026-12-09", "--timeout 10"):
            self.assertIn(flag, joined)
        self.assertNotIn("--allow-unauthenticated ", joined + " ")

    def test_image_lives_in_the_lab_repository(self):
        self.assertEqual(deploy.image_path("p-123456", "abc"),
                         "us-central1-docker.pkg.dev/p-123456/cloud360-lab/cloud360-scoring:abc")

    def test_environment_strips_injected_credentials(self):
        with patch.dict("os.environ", {"GOOGLE_APPLICATION_CREDENTIALS": "x", "CLOUDSDK_AUTH_ACCESS_TOKEN": "t",
                                       "AWS_PROFILE": "p", "ARM_CLIENT_SECRET": "s", "PATH": "keep"}):
            env = deploy_common.clean_env()
        for name in ("GOOGLE_APPLICATION_CREDENTIALS", "CLOUDSDK_AUTH_ACCESS_TOKEN", "AWS_PROFILE", "ARM_CLIENT_SECRET"):
            self.assertNotIn(name, env)
        self.assertEqual(env["PATH"], "keep")

    def test_emails_are_scrubbed_from_evidence_text(self):
        self.assertEqual(deploy_common.scrub("ERROR: user someone@example.com denied"), "ERROR: user <email> denied")


if __name__ == "__main__":
    unittest.main()
