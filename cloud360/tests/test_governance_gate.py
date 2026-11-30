from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from cloud360.governance_gate import CONTRACT, decide_policy, route_decision


class GovernanceGateTests(unittest.TestCase):
    def setUp(self):
        self.record = Mock()
        self.consumer = Mock()
        self.allow = {"schema_version": CONTRACT, "decision": "allow", "risk_level": "low",
                      "policy_ids": [], "pii_count": 0}

    def test_allow_records_before_dispatch(self):
        order = []
        self.assertTrue(route_decision(self.allow, lambda d: order.append(("audit", d)),
                                       lambda d: order.append(("consumer", d))))
        self.assertEqual(order, [("audit", self.allow), ("consumer", self.allow)])

    def test_only_plain_allow_without_detections_is_forwarded(self):
        for change in ({"decision": "deny"}, {"decision": "requires_human_review"},
                       {"decision": "allow_with_mitigation"}, {"pii_count": 1}):
            self.assertFalse(route_decision({**self.allow, **change}, self.record, self.consumer))
        self.assertEqual(self.record.call_count, 4)
        self.consumer.assert_not_called()

    def test_malformed_decision_never_reaches_audit_or_consumer(self):
        for change in ({"schema_version": "future"}, {"raw_input": "synthetic"}, {"pii_count": True}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "invalid governance decision"):
                route_decision({**self.allow, **change}, self.record, self.consumer)
        self.record.assert_not_called()
        self.consumer.assert_not_called()

    def test_audit_failure_prevents_dispatch(self):
        self.record.side_effect = OSError("test audit failure")
        with self.assertRaises(OSError):
            route_decision(self.allow, self.record, self.consumer)
        self.consumer.assert_not_called()

    def test_detected_categories_are_evaluated_and_deny_beats_review(self):
        findings = [SimpleNamespace(category=SimpleNamespace(value="personal"), text_span="synthetic")]
        policy = SimpleNamespace(status=SimpleNamespace(value="deny"), risk_level=SimpleNamespace(value="critical"),
                                 policy_id="POL-002")
        evaluate = Mock(return_value=[policy])
        result = decide_policy(evaluate, findings, "not_personal", "not_determined", {})
        evaluate.assert_called_once_with(["not_personal", "personal"], "not_determined", {})
        self.assertEqual(result, {**self.allow, "decision": "deny", "risk_level": "critical",
                                  "policy_ids": ["POL-002"], "pii_count": 1})
