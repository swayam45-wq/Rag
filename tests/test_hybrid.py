import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from qdrant_client import QdrantClient, models

from finlens.baseline import retrieve
from finlens.hybrid import Hit, RRF_K, bm25, fuse, match_query, normalize, postings


class FusionTests(unittest.TestCase):
    def test_one_based_symmetric_votes_and_missing_rank(self):
        a = Hit(1, 0.9, {"page": 4})
        b = Hit(2, 0.5, {"page": 5})
        c = Hit(3, 1_000, {"page": 6})
        hits = fuse([a, b], [c, b])
        self.assertEqual([h.id for h in hits], [2, 1, 3])
        self.assertAlmostEqual(hits[0].score, 2 / (RRF_K + 2))
        self.assertAlmostEqual(hits[1].score, 1 / (RRF_K + 1))
        self.assertNotIn("bm25_rank", hits[1].payload)
        self.assertEqual(hits[0].payload["dense_rank"], 2)
        self.assertEqual(hits[0].payload["bm25_rank"], 2)
        self.assertEqual(b.payload, {"page": 5})
        self.assertEqual([h.id for h in fuse([c, b], [a, b])], [2, 1, 3])

    def test_normalization_and_literal_query(self):
        self.assertEqual(normalize("Apple’s FY2024 $1,234,567"), "apple 2024 $1234567")
        self.assertEqual(match_query('How did "AWS" OR aws* (H100)?'), '"aws" OR "h100"')
        self.assertEqual(match_query("and the ?"), "")


class LocalIndexTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pipeline = SimpleNamespace(collection="docs", index=Path(folder.name))
        self.marker = self.pipeline.index / "ready.json"
        self.marker.touch()
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        self.client.create_collection("docs", vectors_config=models.VectorParams(
            size=2, distance=models.Distance.COSINE))
        self.encoder = SimpleNamespace(query=lambda question: [1.0, 0.0])
        self.load("Chips")

    def load(self, first):
        self.client.upsert("docs", [
            models.PointStruct(id=i, vector=[1.0, float(i)],
                               payload=dict(document_id="X", page=page, text=text,
                                            section=title, chunk_index=i))
            for i, (page, text, title) in enumerate([
                (1, first, None), (1, "Graviton4 2024", "Amazon"),
                (2, "Cloud 123,456", None), (3, "Unrelated", None)
            ])
        ])

    def test_literal_fts_and_nonmatches(self):
        with postings(self.client, self.pipeline, 4) as db:
            self.assertEqual(bm25(db, "!!!"), [])
            self.assertEqual(bm25(db, "unknown"), [])
            self.assertEqual([h.id for h in bm25(db, 'Amazon "FY2024"')], [1])
            self.assertEqual([h.id for h in bm25(db, "123456")], [2])
            self.assertEqual([h.id for h in bm25(db, "chips")], [0])
            self.assertEqual(bm25(db, "metadata:chunk_index"), [])
            self.assertGreater(bm25(db, "Graviton4")[0].score, 0)

    def test_fuse_chunks_before_deduplicating_pages(self):
        with postings(self.client, self.pipeline, 4) as db:
            hits = retrieve(self.client, self.encoder, "Graviton4", 4, self.pipeline, lexical=db)
            self.assertEqual([h.id for h in hits], [1, 2, 3])
            self.assertEqual(hits[0].payload["dense_rank"], 2)
            self.assertEqual(hits[0].payload["bm25_rank"], 1)
            fallback = retrieve(self.client, self.encoder, "unknown", 4, self.pipeline, lexical=db)
            self.assertEqual([h.id for h in fallback], [0, 2, 3])
            self.assertEqual(retrieve(self.client, None, "unknown", 4, self.pipeline, lexical=db), [])

    def test_cache_reuse_and_invalidation(self):
        with postings(self.client, self.pipeline, 4) as db:
            self.assertTrue(bm25(db, "chips"))
        with postings(None, self.pipeline, 4) as db:
            self.assertTrue(bm25(db, "chips"))
        self.load("Replacement")
        later = self.marker.stat().st_mtime_ns + 2_000_000_000
        os.utime(self.marker, ns=(later, later))
        with postings(self.client, self.pipeline, 4) as db:
            self.assertFalse(bm25(db, "chips"))
            self.assertTrue(bm25(db, "Replacement"))
