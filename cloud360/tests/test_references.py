import json
import unittest

from tools import references as refs


def registry():
    return json.loads(refs.OUT_JSON.read_text(encoding="utf-8"))


def modules():
    return json.loads(refs.MODULES.read_text(encoding="utf-8"))["modules"]


class ReferenceRegistryTests(unittest.TestCase):
    def test_committed_registry_holds_the_invariants(self):
        self.assertEqual(refs.invariants(registry(), modules()), [])

    def test_committed_markdown_is_current(self):
        self.assertEqual(refs.render(registry()), refs.OUT_MD.read_text(encoding="utf-8"))

    def test_every_row_has_license_class_and_decision(self):
        for row in registry()["references"]:
            with self.subTest(repo=row["repo"]):
                self.assertTrue(row["license"] and row["license_risk"] and row["decision"])
                self.assertTrue(row["url"].startswith("https://github.com/"))
                if row["lab_usage"]:
                    self.assertTrue(row["consumers"], "used by the lab but no consuming module")

    def test_nothing_was_cloned_and_reviewed_consumers_exist(self):
        self.assertEqual(registry()["cloned"], 0)
        ids = {m["id"] for m in modules()}
        for key, consumers in refs.CONSUMERS.items():
            with self.subTest(repo=key):
                self.assertFalse(set(consumers) - ids)


class ReferenceRulesTests(unittest.TestCase):
    def test_extraction_keeps_first_section_and_strips_punctuation(self):
        text = "# A\nver https://github.com/Org/Repo.git, e\n## B\nhttps://github.com/org/repo).\n"
        self.assertEqual(refs.megaprompt_refs(text), {"org/repo": ("Org/Repo", "A")})

    def test_license_classes(self):
        self.assertEqual(refs.classify("x/y", "MIT", False)[2], "PERMISSIVA")
        self.assertEqual(refs.classify("x/y", "AGPL-3.0", False)[2], "COPYLEFT_REDE")
        self.assertEqual(refs.classify("x/y", "NONE", False)[2], "SEM_LICENÇA")
        self.assertEqual(refs.classify("x/y", "NONE", True)[2], "PRÓPRIO_SEM_LICENÇA")
        self.assertEqual(refs.classify("metabase/metabase", "NOASSERTION", False)[0], "AGPL-3.0 + comercial")

    def test_unlicensed_code_used_by_the_lab_is_a_problem(self):
        data = {"cloned": 0, "references": [{"repo": "a/b", "consumers": [], "lab_usage": ["pacote Python b"],
                                             "license_risk": "SEM_LICENÇA"}]}
        self.assertTrue(refs.invariants(data, modules()))


if __name__ == "__main__":
    unittest.main()
