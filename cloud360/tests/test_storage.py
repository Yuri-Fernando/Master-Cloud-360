import unittest
from unittest.mock import patch

from cloud360.sandbox import docker_client, published_port
from cloud360.storage import OBJECT, PAYLOAD, prove_storage, require_local_url


class StorageWorkflowTests(unittest.TestCase):
    def operations(self, download=PAYLOAD):
        operations = []
        containers = set()
        objects = set()

        def check(label, fn):
            operations.append(label)
            return fn()

        return {
            "create_container": lambda: containers.add("bucket"),
            "list_containers": lambda: containers,
            "upload": lambda: objects.add(OBJECT),
            "list_objects": lambda: objects,
            "download": lambda: download,
            "delete_object": lambda: objects.remove(OBJECT),
            "delete_container": lambda: containers.remove("bucket"),
        }, check, operations

    def test_storage_success_verifies_cleanup(self):
        ops, check, calls = self.operations()
        prove_storage(ops, "bucket", check)
        self.assertEqual(len(calls), 9)
        self.assertEqual(calls[-1], "verify_container_removed")

    def test_checksum_mismatch_still_cleans_up(self):
        ops, check, calls = self.operations(b"corrupt")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            prove_storage(ops, "bucket", check)
        self.assertEqual(calls[-2:], ["delete_object", "delete_container"])

    def test_create_failure_does_not_delete_unowned_resources(self):
        ops, check, calls = self.operations()
        ops["create_container"] = lambda: self.fail("already exists")
        with self.assertRaises(AssertionError):
            prove_storage(ops, "bucket", check)
        self.assertEqual(calls, ["create_container"])

    def test_only_run_loopback_origin_is_valid(self):
        require_local_url("http://127.0.0.1:4577/account", 4577)
        for url in ("https://127.0.0.1:4577/", "http://localhost:4577/",
                    "http://127.0.0.1:4578/", "http://127.0.0.1:4577@example.com",
                    "http://169.254.169.254/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                require_local_url(url, 4577)
        self.assertEqual(published_port("127.0.0.1:4577"), 4577)
        for binding in ("0.0.0.0:4577", "[::]:4577", "127.0.0.1:65536"):
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                published_port(binding)

    def test_docker_remote_context_is_rejected_before_engine_access(self):
        with patch("cloud360.sandbox.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "ssh://remote.example"
            with self.assertRaisesRegex(ValueError, "local Docker socket"):
                docker_client("remote")
        self.assertEqual(run.call_count, 1)
