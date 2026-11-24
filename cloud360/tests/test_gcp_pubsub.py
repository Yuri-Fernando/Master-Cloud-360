import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from cloud360.gcp_pubsub import MESSAGE, prove_pubsub


class PubSubWorkflowTests(unittest.TestCase):
    def workflow(self, data=MESSAGE):
        names = ("create_topic", "create_subscription", "publish_message",
                 "pull_message", "acknowledge_message", "verify_no_redelivery",
                 "delete_subscription", "verify_subscription_removed",
                 "delete_topic", "verify_topic_removed")
        ops = {name: Mock() for name in names}
        ops["publish_message"].return_value = "message-1"
        ops["pull_message"].return_value = SimpleNamespace(
            message=SimpleNamespace(message_id="message-1", data=data), ack_id="ack-1")
        steps = []

        def check(name, operation):
            steps.append(name)
            return operation()

        return ops, steps, check

    def test_deliver_ack_and_verify_cleanup(self):
        ops, steps, check = self.workflow()
        prove_pubsub(ops, check)
        ops["acknowledge_message"].assert_called_once_with("ack-1")
        self.assertEqual(len(steps), 11)
        self.assertEqual(steps[-1], "verify_topic_removed")

    def test_invalid_payload_still_deletes_owned_resources(self):
        ops, steps, check = self.workflow(b"invalid")
        with self.assertRaisesRegex(ValueError, "payload"):
            prove_pubsub(ops, check)
        ops["acknowledge_message"].assert_not_called()
        self.assertEqual(steps[-2:], ["delete_subscription", "delete_topic"])

    def test_create_subscription_failure_only_deletes_owned_topic(self):
        ops, steps, check = self.workflow()
        ops["create_subscription"].side_effect = RuntimeError("already exists")
        with self.assertRaises(RuntimeError):
            prove_pubsub(ops, check)
        ops["delete_subscription"].assert_not_called()
        self.assertEqual(steps, ["create_topic", "create_subscription", "delete_topic"])
