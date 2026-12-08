"""RAG regression fix (REAUDITORIA section 6): windowed indexing, parent citation, pre-registered selection rule."""

import os
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from cloud360 import rag_governed as rag
from cloud360 import rag_proof, rag_retrieval_study as study


def tokenizer(text):
    """One token per whitespace word, plus the two special tokens a sentence-transformer adds."""
    return {"input_ids": [0] + text.split() + [0]}


def chunk(n_words, section="Seção", cid="doc.md#s"):
    return rag.Chunk(id=cid, source="doc.md", section=section, tenant="shared", source_sha256="0" * 64,
                     text=" ".join(f"w{i}" for i in range(n_words)))


class WindowTests(unittest.TestCase):
    def test_every_window_fits_the_model_and_carries_the_prefix(self):
        for size in (1, 5, 40, 113, 500):
            out = rag.windows(chunk(size), tokenizer, "Título", limit=30, overlap=5)
            for text in out:
                self.assertLessEqual(len(tokenizer(text)["input_ids"]), 30)
                self.assertTrue(text.startswith("Título · Seção\n"))

    def test_windows_cover_every_word_with_overlap(self):
        out = rag.windows(chunk(200), tokenizer, "T", limit=30, overlap=5)
        bodies = [text.split("\n", 1)[1].split() for text in out]
        self.assertEqual({w for b in bodies for w in b}, set(chunk(200).text.split()))
        for left, right in zip(bodies, bodies[1:]):
            self.assertEqual(left[-5:], right[:5])

    def test_short_chunk_is_one_window(self):
        self.assertEqual(rag.windows(chunk(3), tokenizer, "T", limit=30), ["T · Seção\nw0 w1 w2"])

    def test_word_longer_than_the_limit_still_progresses(self):
        long = rag.Chunk(id="x", source="doc.md", section="S", tenant="shared", source_sha256="0" * 64, text="a " + "b" * 10 + " c")
        out = rag.windows(long, lambda text: {"input_ids": list(text)}, "T", limit=8, overlap=1)
        self.assertGreaterEqual(len(out), 3)


class Retrieved:
    def __init__(self, ids):
        self.ids = ids

    def invoke(self, query):
        return [SimpleNamespace(metadata={"id": i}) for i in self.ids]


class ParentCitationTests(unittest.TestCase):
    def make(self, ids, workdir):
        retriever = rag_proof.OmniMindRetriever.__new__(rag_proof.OmniMindRetriever)
        chunks = [chunk(3, cid=c) for c in ("a", "b", "c", "d")]
        retriever.by_id, retriever.workdir, retriever.retriever = {c.id: c for c in chunks}, workdir, Retrieved(ids)
        return retriever

    def test_windows_of_one_chunk_cite_it_once(self):
        with TemporaryDirectory() as folder:
            found = self.make(["a", "a", "b", "a", "c", "d"], folder).search("q", k=3)
        self.assertEqual([c.id for c in found], ["a", "b", "c"])

    def test_search_restores_the_working_directory(self):
        cwd = os.getcwd()
        with TemporaryDirectory() as folder:
            self.make(["a"], folder).search("q")
        self.assertEqual(os.getcwd(), cwd)


def variant(gate=True, vector=1.0, hybrid=1.0, wrong=()):
    sets = lambda v: {name: {"hit_at_3": v} for name in ("grounded", "independent", "known_items")}
    return {"vector_precision_gate": {"passes_precision_gate": gate}, "vector": sets(vector), "hybrid": sets(hybrid),
            "hybrid_grounded_answers": {"wrong_answers": list(wrong)}}


class SelectionRuleTests(unittest.TestCase):
    def test_any_lowered_metric_rejects_even_if_the_gate_passes(self):
        result = {"variants": {"baseline": variant(gate=False, vector=0.5), "normalized": variant(gate=False),
                               "contextual": variant(vector=0.4), "windows": variant(hybrid=0.99),
                               "windows_norm": variant(vector=0.6)}}
        decision = study.decide(result)
        self.assertEqual(decision["candidate"], "windows_norm")
        self.assertIn("falha no portão de precisão", decision["rejections"]["normalized"])
        self.assertTrue(decision["rejections"]["contextual"])
        self.assertTrue(decision["rejections"]["windows"])
        self.assertFalse(decision["baseline_passes_gate"])

    def test_no_candidate_when_nothing_qualifies(self):
        result = {"variants": {name: variant(gate=False) for name in study.VARIANTS}}
        self.assertIsNone(study.decide(result)["candidate"])

    def test_hybrid_wrong_answer_rejects(self):
        result = {"variants": {name: variant() for name in study.VARIANTS}}
        result["variants"]["normalized"] = variant(wrong=["lambda_runtime"])
        self.assertEqual(study.decide(result)["candidate"], "contextual")

    def test_independent_questions_are_not_the_gate_questions(self):
        gate = {case[0] for case in rag_proof.GROUNDED}
        self.assertEqual(len(study.INDEPENDENT), 15)
        self.assertFalse(gate & {row[0] for row in study.INDEPENDENT})


if __name__ == "__main__":
    unittest.main()
