from contextlib import ExitStack
import os
import unittest
from unittest import mock

from botocore.exceptions import ClientError

from cloud360 import aws_data_proof as proof


class AwsDataGuardTests(unittest.TestCase):
    def test_client_never_reads_a_real_profile_and_only_talks_to_loopback(self):
        with mock.patch.dict(os.environ, {"AWS_PROFILE": "real", "AWS_ENDPOINT_URL": "https://sqs.us-east-1.amazonaws.com"}):
            with ExitStack() as stack:
                sqs = proof.client("sqs", stack)
                self.assertEqual(os.environ["AWS_CONFIG_FILE"], os.devnull)
                self.assertEqual(os.environ["AWS_SHARED_CREDENTIALS_FILE"], os.devnull)
                self.assertNotIn("AWS_PROFILE", os.environ)
                self.assertEqual(sqs.meta.endpoint_url, f"http://127.0.0.1:{proof.PORT}")
                self.assertEqual(sqs._request_signer._credentials.access_key, "test")

    def test_guard_refuses_a_non_loopback_request(self):
        with self.assertRaises(ValueError):
            proof.require_local_url("https://sqs.us-east-1.amazonaws.com/", proof.PORT)
        proof.require_local_url(f"http://127.0.0.1:{proof.PORT}/", proof.PORT)


class AwsDataVerdictTests(unittest.TestCase):
    def error(self, code):
        return ClientError({"Error": {"Code": code, "Message": "x"}}, "Op")

    def test_unimplemented_operation_is_skip_and_real_error_is_fail(self):
        p = proof.Proof()
        p.check("unsupported", lambda: (_ for _ in ()).throw(self.error("UnknownOperationException")))
        p.check("refused", lambda: (_ for _ in ()).throw(self.error("AccessDenied")))
        self.assertEqual([c["status"] for c in p.checks], ["SKIP", "FAIL"])

    def test_detail_cannot_override_the_verdict(self):
        p = proof.Proof()
        p.check("x", lambda: (False, {"status": "PASS", "name": "other"}))
        self.assertEqual((p.checks[0]["name"], p.checks[0]["status"]), ("x", "FAIL"))


if __name__ == "__main__":
    unittest.main()
