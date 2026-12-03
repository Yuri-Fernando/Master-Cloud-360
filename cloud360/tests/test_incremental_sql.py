from contextlib import closing
from datetime import date
import unittest

from cloud360 import incremental_sql as cdc

try:
    import duckdb
except ImportError:  # the proof itself requires DuckDB; the tests say so instead of failing obscurely
    duckdb = None

SEED = {"tenant_id": "tenant-a", "event_id": "evt-1", "customer_id": "c-1",
        "activity_date": date(2026, 11, 1), "amount_minor": 1990}


@unittest.skipIf(duckdb is None, "duckdb is not installed")
class IncrementalSqlTests(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:")
        self.db.execute(cdc.CREATE)

    def tearDown(self):
        self.db.close()

    def test_full_exercise_reconciles_with_reference_gold(self):
        with closing(duckdb.connect(":memory:")) as db:
            hashes = cdc.exercise(db, [SEED])
        self.assertEqual(set(hashes), {"full_load", "incremental", "after_delete"})
        self.assertEqual(len(set(hashes.values())), 3)

    def test_replay_is_idempotent_and_stale_change_cannot_resurrect_a_tombstone(self):
        first = cdc.apply_batch(self.db, [cdc.change(SEED, 1)])
        replay = cdc.apply_batch(self.db, [cdc.change(SEED, 1)])
        deleted = cdc.apply_batch(self.db, [cdc.change(SEED, 2, "delete")])
        stale = cdc.apply_batch(self.db, [cdc.change(SEED, 1)])
        self.assertEqual((first["applied"], replay["replay"], deleted["applied"], stale["stale"]), (1, 1, 1, 1))
        self.assertEqual(self.db.execute(cdc.GOLD).fetchall(), [])

    def test_conflicting_revision_rolls_back_the_whole_batch(self):
        cdc.apply_batch(self.db, [cdc.change(SEED, 1)])
        other = {**SEED, "event_id": "evt-2"}
        batch = [cdc.change(other, 1), cdc.change({**SEED, "amount_minor": 1}, 1)]
        with self.assertRaisesRegex(ValueError, "conflicting CDC revision"):
            cdc.apply_batch(self.db, batch)
        self.assertEqual(self.db.execute("SELECT count(*) FROM cdc").fetchone()[0], 1)

    def test_invalid_operation_or_sequence_is_refused(self):
        for row in (cdc.change(SEED, 1, "merge"), cdc.change(SEED, -1), (*cdc.change(SEED, 1)[:2], "1", "upsert",
                                                                         "c-1", "2026-11-01", 1)):
            with self.subTest(row=row), self.assertRaises(ValueError):
                cdc.apply_batch(self.db, [row])

    def test_reconcile_detects_divergence(self):
        cdc.apply_batch(self.db, [cdc.change(SEED, 1)])
        with self.assertRaisesRegex(ValueError, "differs from reference Gold"):
            cdc.reconcile(self.db, [{**SEED, "amount_minor": 1}])


if __name__ == "__main__":
    unittest.main()
