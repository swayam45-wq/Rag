import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace
from tokenizers.processors import BertProcessing

from finlens.baseline import candidate_audit
from finlens.hybrid import Hit
from finlens.rerank import BATCH, LIMIT, POOL, Reranker, passage_text, rerank


class RerankingTests(unittest.TestCase):
    def setUp(self):
        self.hits = [Hit(i, 1 / (i + 60), {"document_id": "X", "page": i + 1})
                     for i in range(POOL + 3)]
        self.records = [SimpleNamespace(id=h.id, payload={**h.payload, "text": str(h.id)})
                        for h in self.hits[:POOL]]
        self.client = Mock()
        self.client.retrieve.return_value = self.records[::-1]
        self.model = Mock()
        self.model.labels = {"X": "Example FY2024"}

    def test_align_by_id_keep_tail_and_break_ties_by_hybrid_order(self):
        self.model.predict.return_value = [0.0] * (POOL - 1) + [3.0]
        ranked = rerank(self.client, "docs", self.model, "question", self.hits)
        self.client.retrieve.assert_called_once_with("docs", ids=list(range(POOL)))
        self.model.predict.assert_called_once_with(
            "question", [f"Example FY2024\n{i}" for i in range(POOL)])
        self.assertEqual(ranked[0].id, POOL - 1)
        self.assertEqual(ranked[0].payload["hybrid_rank"], POOL)
        self.assertEqual(ranked[0].payload["rrf_score"], self.hits[POOL - 1].score)
        self.assertEqual([h.id for h in ranked[1:POOL]], list(range(POOL - 1)))
        self.assertEqual(ranked[POOL:], self.hits[POOL:])
        self.assertNotIn("hybrid_rank", self.hits[0].payload)

    def test_empty_and_partial_pools(self):
        self.assertEqual(rerank(self.client, "docs", self.model, "q", []), [])
        self.client.retrieve.assert_not_called()
        self.client.retrieve.return_value = self.records[:1]
        self.model.predict.return_value = [-4.0]
        ranked = rerank(self.client, "docs", self.model, "q", self.hits[:1])
        self.assertEqual(ranked[0].score, -4.0)
        with self.assertRaisesRegex(RuntimeError, "Missing candidate"):
            rerank(self.client, "docs", self.model, "q", self.hits[:2])

    def test_heading_and_document_context_only_once(self):
        payload = dict(document_id="X", section="Sales", text="Sales\nProducts")
        expected = "Example FY2024\nSales\nProducts"
        self.assertEqual(passage_text(payload, self.model.labels), expected)
        payload["text"] = "Products"
        self.assertEqual(passage_text(payload, self.model.labels), expected)

    def test_audit_distinguishes_candidate_page_from_quoted_passage(self):
        hits = self.hits + [Hit(100, 0.01, {"document_id": "Y", "page": 1})]
        evidence = [dict(document_id="X", page=POOL, quotes=["first"]),
                    dict(document_id="Y", page=1, quotes=["second"])]
        passages = {("X", POOL): "first"}
        audit = candidate_audit(hits, passages, evidence)
        self.assertTrue(audit["candidate_hit"])
        self.assertFalse(audit["candidate_all"])
        self.assertFalse(audit["candidate_all_quotes"])
        hits[0], hits[-1] = hits[-1], hits[0]
        passages["Y", 1] = "different paragraph"
        audit = candidate_audit(hits, passages, evidence)
        self.assertTrue(audit["candidate_all"])
        self.assertFalse(audit["candidate_all_quotes"])
        passages["Y", 1] = "second"
        self.assertTrue(candidate_audit(hits, passages, evidence)["candidate_all_quotes"])

    def test_pair_segments_truncation_padding_and_partial_batch(self):
        tokenizer = Tokenizer(WordLevel(
            {"[PAD]": 0, "[CLS]": 1, "[SEP]": 2, "q": 3, "a": 4, "[UNK]": 5},
            unk_token="[UNK]"))
        tokenizer.pre_tokenizer = Whitespace()
        tokenizer.post_processor = BertProcessing(("[SEP]", 2), ("[CLS]", 1))
        tokenizer.enable_truncation(max_length=LIMIT, strategy="only_second")
        tokenizer.enable_padding()
        model = Reranker.__new__(Reranker)
        model.tokenizer = tokenizer
        model.session = Mock()
        model.session.run.side_effect = [[np.zeros((BATCH, 1))], [np.ones((1, 1))]]
        scores = model.predict("q", ["a " * 600] + ["a"] * BATCH)
        self.assertEqual(scores, [0.0] * BATCH + [1.0])
        inputs = model.session.run.call_args_list[0].args[1]
        self.assertEqual(inputs["input_ids"].shape, (BATCH, LIMIT))
        self.assertEqual(inputs["input_ids"][0, :4].tolist(), [1, 3, 2, 4])
        self.assertEqual(inputs["token_type_ids"][1, :5].tolist(), [0, 0, 0, 1, 1])
        self.assertEqual(inputs["attention_mask"][1].sum(), 5)
        model.session.run.side_effect = [[np.array([[np.nan]])]]
        with self.assertRaisesRegex(ValueError, "Invalid"):
            model.predict("q", ["a"])
