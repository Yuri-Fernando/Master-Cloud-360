"""Dashboard consolidation (REAUDITORIA §10): RAG study, supply chain and restore read only verified evidence."""

import unittest

from cloud360 import platform

SUMMARIES = (("rag_study_", platform.rag_study_summary), ("supply_chain_", platform.supply_chain_summary),
             ("oracle_restore_", platform.restore_summary))


def tampered(prefix, stage):
    return {f"{prefix}x": {"runs": [{"run_id": "r", "finished_utc": "2026-12-08T00:00:00",
                                     "artifact": f"_private/cloud360/evidence/{stage}/none.json", "sha256": "0" * 64}]}}


class ConsolidatedViewTests(unittest.TestCase):
    def test_no_registration_means_no_evidence(self):
        for _, summary in SUMMARIES:
            self.assertEqual(summary({})["state"], "NO_EVIDENCE")

    def test_missing_or_tampered_artifact_is_never_shown(self):
        stages = {"rag_study_": "rag_study", "supply_chain_": "supply_chain", "oracle_restore_": "oracle_restore"}
        for prefix, summary in SUMMARIES:
            view = summary(tampered(prefix, stages[prefix]))
            self.assertIn(view["state"], ("EVIDENCE_MISSING", "EVIDENCE_INVALID"), prefix)
            self.assertNotIn("status", view)

    def test_artifact_outside_its_stage_is_refused(self):
        index = tampered("supply_chain_", "pr32")
        self.assertEqual(platform.supply_chain_summary(index)["state"], "EVIDENCE_INVALID")

    def test_views_embed_the_summaries(self):
        index = platform.read_json(platform.INDEX)
        rag, images = platform.rag_view(index), platform.image_scan_view(index)
        if rag["state"] == "HISTORICAL_EVIDENCE":
            self.assertIn("retrieval_study", rag)
        if images["state"] == "HISTORICAL_EVIDENCE":
            self.assertIn("supply_chain", images)
            self.assertIn("backup_restore", images)

    def test_registered_study_decision_matches_the_adopted_indexing(self):
        index = platform.read_json(platform.INDEX)
        study = platform.rag_study_summary(index)
        if study["state"] != "HISTORICAL_EVIDENCE":
            self.skipTest("study artifact not on this machine")
        self.assertEqual(study["decision"]["candidate"], "windows_norm")
        rag = platform.rag_view(index)
        self.assertIn("windows", rag["omnimind_backend"]["indexing"])


if __name__ == "__main__":
    unittest.main()
