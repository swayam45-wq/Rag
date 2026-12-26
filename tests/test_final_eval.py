"""Held-out evaluation checks. No Ollama, model downloads or Ragas installation required."""
import asyncio
from copy import deepcopy
import unittest
from unittest.mock import AsyncMock, patch
from collections import Counter

from finlens import final_eval as runner
from finlens import phase11_score as scoring
from finlens.metrics import score, summarize
from finlens.ragas_eval import SNAPSHOTS, file_hash, read, average


class FrozenTests(unittest.TestCase):
    def setUp(self):
        self.lock = read(runner.LOCK)
        self.rows = {r["id"]: r for r in runner.generation_rows()}

    def test_snapshot_hashes(self):
        for name in SNAPSHOTS:
            saved = read(runner.RESULTS / f"{name}-v1-dev.json")
            self.assertEqual(scoring.digest(saved["settings"]), self.lock["settings"][name])
        self.assertEqual(len(self.rows), 10)
        self.assertEqual(self.lock["generation"], "structured-hybrid")

    def test_published_report_has_complete_pairs_and_no_private_material(self):
        report = read(runner.RESULTS / "phase-11.json")
        self.assertEqual(report["lock_sha256"], file_hash(runner.LOCK))
        self.assertEqual(set(report["retrieval"]), set(SNAPSHOTS))
        self.assertEqual(set(report["generation"]), set(self.lock["models"]))
        for run in report["retrieval"].values():
            self.assertEqual(summarize(run["results"]), run["overall"])
            self.assertCountEqual((item["id"] for item in run["results"]), self.rows.keys())
        records = []
        for run in report["generation"].values():
            records.extend(run["results"])
            counts = Counter(row["status"] for row in run["results"])
            self.assertEqual(counts, Counter(run["outcomes"]))
            if not counts["answered"]:
                self.assertTrue(all(value is None for value in run["answered_only"].values()))
        scoring.check_pairing(self.rows, records)
        self.assertFalse({"drafts", "samples", "vectors"} & report.keys())
        for record in records:
            if record["status"] != "answered":
                self.assertFalse({"content", "response", "reverse_question", "citations"} & record.keys())

    def test_reject_changed_model_even_if_tag_is_unchanged(self):
        plan = self.lock.copy()
        installed = plan.pop("ollama").copy()
        installed[self.lock["judge"]] = "other-weights"
        with patch.object(runner, "plan", return_value=plan), patch.object(
                runner, "installed", return_value=installed):
            with self.assertRaisesRegex(ValueError, "Frozen inputs"):
                runner.check_lock(live=True)

    def paired(self):
        samples, results, ranking = {}, [], []
        sources = [dict(file="doc.pdf", page=i, passage="evidence") for i in range(1, 6)]
        for uid, row in self.rows.items():
            sample = dict(id=uid, question=row["question"], prompt_hash=self.lock["prompt_hash"],
                          sources=deepcopy(sources))
            samples[uid] = sample
            ranking.append(dict(id=uid, top_5=[f"doc#{i}" for i in range(1, 6)]))
            for model in self.lock["models"]:
                results.append(dict(id=uid, model=model, status="withheld", origin="phase-11",
                                    input_sha256=runner.benchmark.digest(sample)))
        return dict(lock_sha256=file_hash(runner.LOCK), samples=samples, results=results,
                    runs={name: dict(results=ranking) for name in SNAPSHOTS})

    def test_reject_changed_passage_even_if_page_is_unchanged(self):
        bundle = self.paired()
        scoring.check_inputs(bundle, self.lock, self.rows)
        first = next(iter(bundle["samples"].values()))
        first["sources"][0]["passage"] = "different"
        with self.assertRaisesRegex(ValueError, "Unmatched evidence"):
            scoring.check_inputs(bundle, self.lock, self.rows)

    def test_reject_failed_runs_and_private_text(self):
        for change in [dict(status="error"), dict(response="private"), dict(origin="phase-7"),
                       dict(status="answered", response="answer", citations=["other#2"])]:
            with self.subTest(change=change):
                bundle = self.paired()
                bundle["results"][0].update(change)
                with self.assertRaises(ValueError):
                    scoring.check_inputs(bundle, self.lock, self.rows)

    def test_rank_checks_include_positions_and_comparison_coverage(self):
        evidence = [dict(document_id=name, page=1) for name in ("A", "B")]
        pages = [(name, 1) for name in "CADFE"]
        item = dict(id="id", top_5=[f"{d}#{p}" for d, p in pages], all_quotes_at_5=False,
                    **score(pages, evidence))
        run = dict(results=[item], overall=summarize([item]), all_quotes_at_5=0)
        metrics = AsyncMock()
        metrics.contexts.return_value = (0.2, 0.5)

        def run_scores():
            asyncio.run(scoring.score_rankings(metrics, {"id":dict(evidence=evidence)}, {"sample":run}))

        run_scores()
        self.assertEqual(run["recall_at_5"], 0.5)
        item["group_ranks"]["A"] = 3
        with self.assertRaisesRegex(ValueError, "ranks"):
            run_scores()

    def test_missing_and_zero_are_distinct(self):
        self.assertIsNone(average([dict(blocked_draft_metrics={"faithfulness": 1})], "faithfulness"))
        self.assertEqual(average([{}, dict(faithfulness=0)], "faithfulness"), 0)
        with self.assertRaisesRegex(ValueError, "Missing cached"):
            scoring.Vectors({}, offline=True)["missing fixture"]

    def test_blocked_diagnostic_stops_at_first_failure(self):
        sample = dict(question="Which company?", sources=[dict(id=1, company="Apple",
                      fiscal_year=2023, passage="a", file="doc.pdf", page=1)])
        record = dict(content='{"claims":[{"source":1,"text":"a"}]}')
        result = dict(reason="The verifier found insufficient support for a claim.")

        def reject(question, claims, sources, entail):
            entail("premise", "a")
            raise runner.Withheld(result["reason"])

        with patch.object(runner, "verify", side_effect=reject), patch.object(runner, "local_model") as model:
            model.return_value.return_value = 0.2
            self.assertEqual(runner.blocked_draft(sample, record, result), "a")
        self.assertEqual(result["entailment_scores"], [0.2])
        self.assertNotIn("response", result)
