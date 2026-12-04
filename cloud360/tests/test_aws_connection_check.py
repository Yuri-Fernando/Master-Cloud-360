import unittest
from unittest import mock

from tools import aws_connection_check as gate


class AwsConnectionCheckTests(unittest.TestCase):
    def test_without_the_authorisation_flag_nothing_is_called(self):
        with mock.patch("boto3.session.Session") as session, self.assertRaises(SystemExit) as stop:
            gate.main(["--profile", "argus-lab-mcp"])
        self.assertEqual(stop.exception.code, 2)
        session.assert_not_called()

    def test_only_the_readonly_mcp_role_is_accepted(self):
        role = gate.READONLY_ROLE
        self.assertTrue(gate.readonly_identity(f"arn:aws:sts::123456789012:assumed-role/{role}/argus-mcp"))
        for arn in ("arn:aws:iam::123456789012:user/yuri-admin", "arn:aws:iam::123456789012:root",
                    "arn:aws:sts::123456789012:assumed-role/argus-platform-lab-deployer/x",
                    f"arn:aws:sts::123456789012:assumed-role/{role}-evil/x", "garbage"):
            self.assertFalse(gate.readonly_identity(arn), arn)

    def test_wrong_identity_stops_before_any_other_call(self):
        session = mock.MagicMock()
        sts = mock.MagicMock()
        sts.get_caller_identity.return_value = {"Account": "123456789012",
                                                "Arn": "arn:aws:iam::123456789012:user/yuri-admin"}
        session.client.side_effect = lambda name, **_: sts if name == "sts" else self.fail(f"{name} was called")
        check = gate.Check("argus-lab-mcp")
        with mock.patch("boto3.session.Session", return_value=session), \
             mock.patch.object(gate.Check, "finish", side_effect=lambda started: {"status": "FAIL"}):
            self.assertEqual(check.execute()["status"], "FAIL")
        self.assertEqual([c["name"] for c in check.checks], ["identity_is_the_readonly_mcp_role"])
        self.assertEqual(check.facts["account"], "********9012")

    def test_inventory_counts_only_billable_resources(self):
        session = mock.MagicMock()
        ec2 = mock.MagicMock()
        ec2.describe_instances.return_value = {"Reservations": [{"Instances": [{}, {}]}]}
        ec2.describe_volumes.return_value = {"Volumes": []}
        ec2.describe_addresses.return_value = {"Addresses": []}
        ec2.describe_nat_gateways.return_value = {"NatGateways": [{"State": "deleted"}]}
        other = mock.MagicMock()
        other.list_clusters.return_value = {"clusters": []}
        other.list_functions.return_value = {"Functions": []}
        other.describe_db_instances.return_value = {"DBInstances": []}
        other.list_tables.return_value = {"TableNames": ["t"]}
        session.client.side_effect = lambda name, **_: ec2 if name == "ec2" else other
        counts, errors = gate.regional_inventory(session, "us-east-1")
        self.assertEqual({k: v for k, v in counts.items() if v}, {"ec2_instances": 2, "dynamodb_tables": 1})
        self.assertEqual(errors, {})
        ec2.create_vpc.assert_not_called()


if __name__ == "__main__":
    unittest.main()
