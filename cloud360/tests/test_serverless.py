import ast
import base64
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread
import unittest
import zipfile
import io

from cloud360 import serverless_proof, workload
from cloud360.serverless import adapters, scoring_core
from contracts.validate import validate

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = json.dumps(serverless_proof.SAMPLE)


class CoreTests(unittest.TestCase):
    def test_workload_reuses_the_core_instead_of_a_copy(self):
        for name in ("score", "band", "validate_records", "MODEL_VERSION", "FEATURES", "MAX_BODY"):
            with self.subTest(name=name):
                self.assertIs(getattr(workload, name), getattr(scoring_core, name))

    def test_packaged_files_import_only_the_standard_library(self):
        allowed = set(sys.stdlib_module_names) | {"cloud360", "scoring_core"}
        for name in serverless_proof.PACKAGE:
            tree = ast.parse((ROOT / "cloud360/serverless" / name).read_text(encoding="utf-8"))
            modules = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                       for alias in node.names}
            modules |= {node.module.split(".")[0] for node in ast.walk(tree)
                        if isinstance(node, ast.ImportFrom) and node.module}
            with self.subTest(file=name):
                self.assertLessEqual(modules, allowed)

    def test_predict_statuses(self):
        self.assertEqual(scoring_core.predict("GET", b"")[0], 405)
        self.assertEqual(scoring_core.predict("POST", b"x" * (scoring_core.MAX_BODY + 1))[0], 413)
        self.assertEqual(scoring_core.predict("POST", b"{bad")[0], 400)
        self.assertEqual(scoring_core.predict("POST", b'{"records": []}')[1]["error"], "invalid_records")
        status, payload = scoring_core.predict("POST", SAMPLE.encode())
        self.assertEqual(status, 200)
        self.assertEqual(validate("scoring_result.v1", payload), [])

    def test_package_zip_is_deterministic(self):
        first, second = serverless_proof.package_zip(), serverless_proof.package_zip()
        self.assertEqual(first, second)
        self.assertEqual(sorted(zipfile.ZipFile(io.BytesIO(first)).namelist()), sorted(serverless_proof.PACKAGE))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.reference = scoring_core.encode(scoring_core.predict("POST", SAMPLE.encode())[1])

    def test_lambda_http_api_event(self):
        reply = adapters.lambda_handler(serverless_proof.api_event("POST", SAMPLE), None)
        self.assertEqual(reply["statusCode"], 200)
        self.assertEqual(reply["body"].encode(), self.reference)
        encoded = {**serverless_proof.api_event("POST", base64.b64encode(SAMPLE.encode()).decode()),
                   "isBase64Encoded": True}
        self.assertEqual(adapters.lambda_handler(encoded, None)["body"].encode(), self.reference)
        broken = {**serverless_proof.api_event("POST", "%%%"), "isBase64Encoded": True}
        self.assertEqual(adapters.lambda_handler(broken, None)["statusCode"], 400)
        self.assertEqual(adapters.lambda_handler({}, None)["statusCode"], 405)

    def test_azure_shape(self):
        response = adapters.azure_main(serverless_proof.FakeAzureRequest("post", SAMPLE.encode()))
        self.assertEqual((response.status_code, response.get_body()), (200, self.reference))

    def test_cloud_run_handler_over_http(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), adapters.CloudRunHandler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        try:
            conn.request("POST", "/v1/predict", SAMPLE, {"content-type": "application/json"})
            response = conn.getresponse()
            self.assertEqual((response.status, response.read()), (200, self.reference))
            for method, path, status in (("GET", "/healthz", 200), ("GET", "/v1/predict", 405), ("GET", "/x", 404)):
                conn.request(method, path)
                response = conn.getresponse()
                response.read()
                self.assertEqual(response.status, status, (method, path))
        finally:
            conn.close()
            server.shutdown()
            server.server_close()


class HardeningTests(unittest.TestCase):
    def test_containers_are_hardened_and_never_get_the_docker_socket(self):
        source = (ROOT / "cloud360/serverless_proof.py").read_text(encoding="utf-8")
        for flag in ('"--read-only"', '"--cap-drop", "ALL"', '"no-new-privileges"'):
            self.assertIn(flag, source)
        self.assertNotIn("/var/run/docker.sock:", source)
        self.assertNotIn("0.0.0.0:", source)

    def test_registry_lists_the_serverless_module(self):
        registry = json.loads((ROOT / "cloud360/platform_modules.json").read_text(encoding="utf-8"))
        module = next(row for row in registry["modules"] if row["id"] == "serverless_lab")
        self.assertEqual(module["evidence"], ["pr19"])
        self.assertIn("CLOUD-009", module["capabilities"])



class DockerSocketExceptionTests(unittest.TestCase):
    def test_only_the_owner_authorised_floci_profile_gets_the_docker_socket(self):
        import yaml
        compose = yaml.safe_load((Path(serverless_proof.ROOT) / "cloud360/labs/compose.yml").read_text(encoding="utf-8"))
        with_socket = sorted(name for name, service in compose["services"].items()
                             if any("docker.sock" in str(volume) for volume in service.get("volumes", [])))
        self.assertEqual(with_socket, ["floci-aws-lambda"])
        service = compose["services"]["floci-aws-lambda"]
        self.assertEqual(service["profiles"], ["floci-aws-lambda"])
        self.assertTrue(all(port.startswith("127.0.0.1:") for port in service["ports"]))
        self.assertEqual(service["environment"]["FLOCI_SERVICES_LAMBDA_EPHEMERAL"], "true")
        self.assertEqual(serverless_proof.Proof().profile, "floci-aws")
        self.assertEqual(serverless_proof.Proof(floci_socket=True).profile, "floci-aws-lambda")


if __name__ == "__main__":
    unittest.main()
