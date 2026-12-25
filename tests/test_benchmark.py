import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from finlens import benchmark, ragas_eval


class BenchmarkTests(unittest.TestCase):
    def test_alternatives_count_once_for_recall(self):
        evidence = [
            dict(document_id="A", page=3, alternatives=[{"page": 7}]),
            dict(document_id="B", page=3),
        ]
        pages, groups = ragas_eval.context_ids(["A#3", "A#7", "C#3"], evidence)
        self.assertEqual(set(pages[0]) & set(pages[1]), {"A#3", "A#7"})
        self.assertEqual(len(set(groups[0]) & set(groups[1])), 1)
        self.assertEqual(len(groups[1]), 2)
        with self.assertRaises(ValueError):
            ragas_eval.context_ids(["A#3", "A#3"], evidence)

    def test_pairs_need_same_sources_and_complete_coverage(self):
        rows = {"x": {}, "y": {}}
        results = [dict(id=key, model=model, input_sha256=key)
                   for key in rows for model in ("a", "b")]
        ragas_eval.check_pairing(rows, results)
        for bad in (results[:-1], results + [results[0]], results[2:]):
            with self.assertRaises(ValueError):
                ragas_eval.check_pairing(rows, bad)
        results[0]["input_sha256"] = "changed"
        with self.assertRaises(ValueError):
            ragas_eval.check_pairing(rows, results)

    def test_errors_are_not_abstentions_or_similarity_scores(self):
        rows = {"x": {"answer": None}, "y": {"answer": "reference"}}
        results = [dict(id=key, model=model, input_sha256=key, status=status)
                   for key in rows for model, status in (("a", "error"), ("b", "abstained"))]
        report = ragas_eval.generation_summary(rows, results)
        self.assertEqual(report["a"]["errors"], 2)
        self.assertEqual(report["a"]["unsupported_outcomes"]["abstained"], 0)
        self.assertEqual(report["b"]["unsupported_outcomes"]["abstained"], 1)
        self.assertIsNone(report["b"]["answered_only"]["semantic_similarity"])

    def test_only_failed_calls_retried_and_labels_excluded(self):
        row = dict(id="x", question="Example?", answer="secret", evidence=["label"])
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(benchmark, "RUNS", Path(temp)), \
                patch.object(benchmark, "CACHE", Path(temp)), \
                patch.object(benchmark, "evidence", return_value=["text"]), \
                patch.object(benchmark, "generate") as generate:
            response = ('{"claims":[]}', {})
            generate.side_effect = [response, benchmark.ProviderError("timeout"), response]
            with self.assertRaises(SystemExit):
                benchmark.collect([row], ["a", "b"])
            benchmark.collect([row], ["a", "b"])
            self.assertEqual(generate.call_count, 3)
            for call in generate.call_args_list:
                self.assertEqual(call.args[0].name, "local")
                self.assertEqual(json.loads(call.args[2]), {"question": "Example?", "sources": ["text"]})

    def test_stale_response_rejected(self):
        row = benchmark.dataset()[0]
        record = dict(model="a", input_sha256="stale")
        with self.assertRaises(ValueError):
            benchmark.prepare_score(row, {}, "a", record)

    def test_reference_numbers_must_be_present(self):
        row = dict(id="x", question="Shares?", answer="38% and 62%")
        record = dict(model="a", input_sha256=benchmark.digest({"sources": []}),
                      origin="phase-8", content='{"claims":[{}]}')
        claims = [dict(file="A.pdf", page=3, text="Direct sales were 38%.")]
        with patch.object(benchmark, "assess", return_value=dict(status="answered", claims=claims)):
            result = benchmark.prepare_score(row, {"sources": []}, "a", record)
        self.assertEqual(result["figure_recall"], 0.5)
        self.assertEqual(result["citations"], ["A#3"])
