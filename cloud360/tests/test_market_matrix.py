import json
from pathlib import Path
import unittest

from tools import market_matrix as mm

ROOT = Path(__file__).resolve().parents[2]


def committed():
    return json.loads(mm.OUT_JSON.read_text(encoding="utf-8"))


class MarketSampleTests(unittest.TestCase):
    def test_sample_declares_size_method_and_limits(self):
        sample = mm.read(mm.SAMPLE)
        postings = sample["postings"]
        self.assertEqual(sample["sample_size"], len(postings))
        self.assertEqual(len({p["id"] for p in postings}), len(postings))
        self.assertEqual(len({(p["company"], p["role"]) for p in postings}), len(postings))
        self.assertTrue(sample["method"] and sample["limitations"] and len(sample["source"]["sha256"]) == 64)
        self.assertTrue(all(p["url"].startswith("https://") for p in postings))

    def test_terms_cover_every_capability_and_skip_generic_words(self):
        terms = mm.read(mm.TERMS)["terms"]
        ids = {row["id"] for row in committed()["rows"]}
        self.assertEqual(set(terms), ids)
        generic = {"segurança", "python", "sql", "cloud", "dados", "aws", "azure", "gcp"}
        self.assertFalse(generic & {t.lower() for items in terms.values() for t in items})

    def test_term_boundaries(self):
        compiled = mm.patterns({"a": ["S3"], "b": ["(?<!AI )pipelines"], "c": ["Pub/?Sub"]})
        sample = {"postings": [{"id": "1", "requirements": "S35 e Vertex AI Pipelines"},
                               {"id": "2", "requirements": "Amazon S3, PubSub e pipelines CI"}]}
        self.assertEqual(mm.demand(sample, compiled), {"a": ["2"], "b": ["2"], "c": ["2"]})


class MarketMatrixTests(unittest.TestCase):
    def test_committed_demand_matches_sample_and_terms(self):
        matched = mm.demand(mm.read(mm.SAMPLE), mm.patterns(mm.read(mm.TERMS)["terms"]))
        for row in committed()["rows"]:
            with self.subTest(id=row["id"]):
                self.assertEqual(row["demand"]["postings"], matched[row["id"]])

    def test_committed_levels_match_the_module_registry(self):
        proven = mm.proof_modules(mm.read(mm.MODULES)["modules"])
        for row in committed()["rows"]:
            with self.subTest(id=row["id"]):
                self.assertEqual(row["level"] == "D3", bool(proven.get(row["id"])))
                self.assertEqual(row["modules"], sorted(m["id"] for m in proven.get(row["id"], [])))

    def test_documentation_alone_never_reaches_d3(self):
        self.assertEqual(mm.level("CLOUD-001", "AWS EXEC/API", {}), "D1")
        self.assertEqual(mm.level("CLOUD-001", "GAP", {}), "D0")
        self.assertEqual(mm.level("C360-001", None, {}), "D0")

    def test_score_stays_in_range(self):
        for args in ((0, 6, 0, 1, False), (6, 6, 3, 5, True), (1, 0, 1, 3, False)):
            value, _ = mm.score(*args)
            self.assertTrue(0 <= value <= 100, value)

    def test_generated_files_are_current_when_the_seed_is_available(self):
        try:
            payload, markdown = mm.generate()
        except FileNotFoundError:
            self.skipTest("capability seed is not in the private inbox")
        self.assertEqual(payload, mm.OUT_JSON.read_text(encoding="utf-8"))
        self.assertEqual(markdown, mm.OUT_MD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
