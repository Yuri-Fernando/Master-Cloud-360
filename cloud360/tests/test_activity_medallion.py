from datetime import date
import unittest

from cloud360.activity_medallion import to_gold, to_silver


EVENT = {"event_id": "fixture-01", "event_time": "2026-11-24T23:59:59.1Z",
         "source": "retentiq", "schema_version": "customer_activity.v1",
         "tenant_id": "tenant-01", "customer_id": "customer-01", "event_type": "purchase",
         "correlation_id": "correlation-01", "payload": {"order_id": "order-01", "amount": 19.90}}


class ActivityMedallionTests(unittest.TestCase):
    def test_daily_rollup_is_exact_and_keeps_tenant_boundaries(self):
        rows = to_silver([EVENT,
                          {**EVENT, "event_id": "fixture-02", "payload": {"order_id": "order-02", "amount": .10}},
                          {**EVENT, "tenant_id": "tenant-02"}])
        self.assertEqual(rows[0]["event_time"].microsecond, 100000)
        self.assertEqual(to_gold(rows), [
            {"tenant_id": "tenant-01", "activity_date": date(2026, 11, 24),
             "purchases": 2, "unique_customers": 1, "amount_minor": 2000},
            {"tenant_id": "tenant-02", "activity_date": date(2026, 11, 24),
             "purchases": 1, "unique_customers": 1, "amount_minor": 1990},
        ])

    def test_rejects_duplicate_identity_and_unsupported_activity(self):
        with self.assertRaisesRegex(ValueError, "duplicate Bronze identity"):
            to_silver([EVENT, EVENT])
        with self.assertRaisesRegex(ValueError, "purchase"):
            to_silver([{**EVENT, "event_type": "login"}])

    def test_rejects_invalid_amount_without_rounding(self):
        for amount in (True, -1, 1.001, float("inf"), 10**19):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                to_silver([{**EVENT, "payload": {"order_id": "order-01", "amount": amount}}])
