import unittest

from finlens.compare import compare
from finlens.metrics import quoted_groups


class ComparisonTests(unittest.TestCase):
    def test_exact_quotes_require_all_snippets_from_one_accepted_page(self):
        evidence = [
            dict(document_id="X", page=4, quotes=["Sales", "987"],
                 alternatives=[dict(page=7, quotes=["Cloud sales", "987"])]),
            dict(document_id="Y", page=7, quotes=["123"]),
        ]
        passages = {("X", 4): "Sales 123", ("X", 7): "Cloud\nsales    987"}
        self.assertEqual(quoted_groups(passages, evidence), ["X"])
        passages["X", 7] = "987"
        self.assertEqual(quoted_groups(passages, evidence), [])
        passages["Y", 7] = "Sales 123"
        self.assertEqual(quoted_groups(passages, evidence), ["Y"])

    def test_reject_incompatible_experiments(self):
        report = dict(split="dev", split_sha256="A", settings={"manifest_sha256": "B"},
                      results=[{"id": "Q1"}])
        for update in (dict(split="test"), dict(split_sha256="changed"),
                       dict(settings={"manifest_sha256": "changed"}),
                       dict(results=[{"id": "Q2"}]), dict(results=[{"id": "Q1"}] * 2)):
            with self.subTest(update=update), self.assertRaises(ValueError):
                compare(report, {**report, **update})
