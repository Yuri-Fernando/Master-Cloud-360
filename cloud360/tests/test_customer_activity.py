import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloud360 import customer_activity as activity
from contracts.validate import validate


ORDER = {"event_id": "fixture-event-01", "occurred_at": "2026-11-24T12:00:00Z",
         "order_id": "order-01", "customer_id": "customer-01", "amount": 10}
EVENT = activity.to_customer_activity(ORDER, "tenant-01", "correlation-01")


class CustomerActivityTests(unittest.TestCase):
    def test_retentiq_order_maps_to_valid_purchase(self):
        self.assertEqual(validate(activity.CONTRACT, EVENT), [])
        self.assertEqual(EVENT["event_time"], ORDER["occurred_at"])
        self.assertEqual(EVENT["payload"], {"order_id": "order-01", "amount": 10})
        self.assertEqual(EVENT["event_type"], "purchase")

    def test_idempotency_survives_reopening_the_database(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "inbox.sqlite"
            body = activity.canonical(EVENT)
            self.assertEqual(activity.Inbox(path).ingest(body), "accepted")
            reopened = activity.Inbox(path)
            self.assertEqual(reopened.ingest(body), "duplicate")
            self.assertEqual(reopened.accepted(), [EVENT])
            self.assertEqual(reopened.rejected_reasons(), [])

    def test_out_of_schema_and_malformed_documents_are_quarantined(self):
        with TemporaryDirectory() as folder:
            inbox = activity.Inbox(Path(folder) / "inbox.sqlite")
            future = activity.canonical({**EVENT, "schema_version": "customer_activity.v2"})
            self.assertEqual(inbox.ingest(future), "quarantined")
            self.assertEqual(inbox.ingest(future), "quarantined")
            self.assertEqual(inbox.ingest(b'{"x":1,"x":2}'), "quarantined")
            self.assertEqual(inbox.ingest(b"x" * (activity.MAX_EVENT_BYTES + 1)), "quarantined")
            self.assertEqual(inbox.accepted(), [])
            self.assertEqual(inbox.rejected_reasons(), ["INVALID_JSON", "SCHEMA_REJECTED", "SIZE_LIMIT"])

    def test_same_identity_different_payload_preserves_first_event(self):
        with TemporaryDirectory() as folder:
            inbox = activity.Inbox(Path(folder) / "inbox.sqlite")
            self.assertEqual(inbox.ingest(activity.canonical(EVENT)), "accepted")
            conflict = {**EVENT, "payload": {"amount": 999}}
            self.assertEqual(inbox.ingest(activity.canonical(conflict)), "quarantined")
            other_tenant = {**EVENT, "tenant_id": "tenant-02"}
            self.assertEqual(inbox.ingest(activity.canonical(other_tenant)), "accepted")
            self.assertEqual(inbox.accepted(), [EVENT, other_tenant])
            self.assertEqual(inbox.rejected_reasons(), ["IDENTITY_CONFLICT"])

    def test_ingest_outcomes_are_counted_by_bounded_reason(self):
        before = {key: value for _, key, value in activity.INGEST.samples()}
        with TemporaryDirectory() as folder:
            inbox = activity.Inbox(Path(folder) / "inbox.sqlite")
            inbox.ingest(activity.canonical(EVENT))
            inbox.ingest(activity.canonical(EVENT))
            inbox.ingest(b"not json")
        after = {key: value for _, key, value in activity.INGEST.samples()}
        delta = {dict(key)["outcome"] + "/" + dict(key)["reason"]: value - before.get(key, 0.0)
                 for key, value in after.items() if value != before.get(key, 0.0)}
        self.assertEqual(delta, {"accepted/none": 1.0, "duplicate/none": 1.0, "quarantined/INVALID_JSON": 1.0})
        self.assertNotIn("tenant-01", activity.METRICS.render().decode())

    def test_batch_ingest_matches_single_ingest_and_sees_its_own_writes(self):
        conflict = activity.canonical({**EVENT, "payload": {"amount": 999}})
        batch = [activity.canonical(EVENT), activity.canonical(EVENT), conflict, b"not json"]
        with TemporaryDirectory() as folder:
            inbox = activity.Inbox(Path(folder) / "inbox.sqlite")
            self.assertEqual(inbox.ingest_many(batch), [("accepted", "none"), ("duplicate", "none"),
                                                        ("quarantined", "IDENTITY_CONFLICT"),
                                                        ("quarantined", "INVALID_JSON")])
            self.assertEqual(inbox.accepted(), [EVENT])
            self.assertEqual(inbox.ingest_many(batch[:1]), [("duplicate", "none")])

    def test_batch_ingest_is_atomic_when_the_transaction_fails(self):
        with TemporaryDirectory() as folder:
            inbox = activity.Inbox(Path(folder) / "inbox.sqlite")
            real = inbox._ingest_in
            calls = []

            def failing(db, raw):
                calls.append(raw)
                if len(calls) == 2:
                    raise OSError("simulated crash mid-batch")
                return real(db, raw)

            other = activity.canonical({**EVENT, "event_id": "fixture-event-02"})
            with patch.object(inbox, "_ingest_in", side_effect=failing), self.assertRaises(OSError):
                inbox.ingest_many([activity.canonical(EVENT), other])
            self.assertEqual(inbox.accepted(), [])

    def test_authorial_source_with_unreviewed_digest_is_rejected(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            root = base / "master"
            (root / "ecosystem").mkdir(parents=True)
            (base / "retent").mkdir()
            (root / "ecosystem/repos.json").write_text(json.dumps({
                "repos": {"retentiq": {"local": "retent", "ref": "a" * 40}}
            }), encoding="utf-8")
            with patch.object(activity, "ROOT", root), \
                 patch.object(activity.subprocess, "check_output", return_value=b"unreviewed"):
                with self.assertRaisesRegex(ValueError, "requires review"):
                    activity.pinned_source("retentiq", activity.BUS)
