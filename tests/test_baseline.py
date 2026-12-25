import unittest
from types import SimpleNamespace

from qdrant_client import QdrantClient, models
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from finlens.baseline import retrieve
from finlens.dense import COLLECTION, OVERLAP, SIZE, page_chunks
from finlens.metrics import distinct_pages, score, summarize


class ChunkTests(unittest.TestCase):
    def setUp(self):
        self.tokenizer = Tokenizer(WordLevel(
            {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, "word": 3, "end": 4}, unk_token="[UNK]"))
        self.tokenizer.pre_tokenizer = Whitespace()

    def chunks(self, text):
        return list(page_chunks(self.tokenizer, text, "A", 9))

    def test_blank_and_exact_boundary(self):
        self.assertEqual(self.chunks(" \n "), [])
        [(ids, payload)] = self.chunks("word " * SIZE)
        self.assertEqual(ids, [1] + [3] * SIZE + [2])
        self.assertEqual(payload["page"], 9)

    def test_overlapping_tail(self):
        first, last = self.chunks("word " * SIZE + "end")
        self.assertEqual(last[1]["start_token"], SIZE - OVERLAP)
        self.assertEqual(last[0], [1] + [3] * OVERLAP + [4, 2])
        self.assertEqual(last[1]["text"], "word " * OVERLAP + "end")
        self.assertEqual(first[1]["document_id"], last[1]["document_id"])


class RetrievalTests(unittest.TestCase):
    def test_qdrant_keeps_best_chunk_per_page(self):
        client = QdrantClient(":memory:")
        self.addCleanup(client.close)
        client.create_collection(COLLECTION, vectors_config=models.VectorParams(
            size=2, distance=models.Distance.COSINE))
        client.upsert(COLLECTION, [
            models.PointStruct(id=i, vector=[1.0, float(i)],
                               payload=dict(document_id=doc, page=1, start_token=i))
            for i, doc in enumerate(["A", "A", "B"])
        ])
        encoder = SimpleNamespace(query=lambda question: [1.0, 0.0])
        hits = retrieve(client, encoder, "question", 3)
        self.assertEqual([hit.id for hit in hits], [0, 2])
        self.assertEqual(list(distinct_pages([])), [])

    def test_group_coverage_and_alternatives(self):
        evidence = [dict(document_id="A", page=9, alternatives=[{"page": 2}]),
                    dict(document_id="B", page=1)]
        ranking = [("C", 9), ("A", 2), ("A", 9), ("C", 1), ("C", 2), ("B", 1)]
        partial = score(ranking, evidence)
        self.assertEqual(partial["group_ranks"], {"A": 2, "B": 6})
        self.assertTrue(partial["hit_at_5"])
        self.assertFalse(partial["all_at_5"])
        self.assertEqual(partial["reciprocal_rank"], 0.5)
        complete = score(ranking[1:], evidence)
        self.assertTrue(complete["all_at_5"])
        self.assertTrue(complete["hit_at_1"])
        self.assertEqual(summarize([partial, complete])["mrr"], 0.75)

    def test_missing_and_deep_hits(self):
        evidence = [dict(document_id="A", page=9)]
        ranking = [("B", i) for i in range(1, 7)]
        missing = score(ranking, evidence)
        self.assertIsNone(missing["first_rank"])
        self.assertEqual(missing["reciprocal_rank"], 0)
        deep = score(ranking + [("A", 9)], evidence)
        self.assertEqual(deep["reciprocal_rank"], 1 / 7)
        self.assertFalse(deep["hit_at_5"])
        with self.assertRaises(ValueError):
            score(ranking, [])


if __name__ == "__main__":
    unittest.main()
