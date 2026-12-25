import unittest

from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace
from unstructured.documents.elements import Table, Title

from finlens.dense import DENSE, SIZE, OVERLAP
from finlens.structured import STRUCTURED, partition_page, structured_chunks


class StructuredTests(unittest.TestCase):
    def setUp(self):
        self.tokenizer = Tokenizer(WordLevel(
            {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, "word": 3, "Sales": 4}, unk_token="[UNK]"))
        self.tokenizer.pre_tokenizer = Whitespace()

    def chunks(self, text, page=7):
        return list(structured_chunks(self.tokenizer, text, "X-2024", page))

    def test_empty_page_and_page_isolation(self):
        self.assertEqual(self.chunks("\n  "), [])
        first = self.chunks("Sales\nsome text about this business.")
        second = self.chunks("another page with more detail.", 8)
        self.assertEqual(first[0][1]["section"], "Sales")
        self.assertIsNone(second[0][1]["section"])
        self.assertEqual(second[0][1]["page"], 8)
        self.assertEqual(second[0][1]["document_id"], "X-2024")

    def test_adjacent_headings_and_prose(self):
        chunks = self.chunks("Item 7\nSales\nsales rose from last year.\nCosts\ncosts also rose.")
        self.assertEqual([v["section"] for _, v in chunks], ["Item 7\nSales", "Costs"])
        self.assertNotIn("Costs", chunks[0][1]["text"])
        self.assertEqual([v["chunk_index"] for _, v in chunks], [0, 1])

    def test_layout_rows_units_and_source_metadata(self):
        text = "Sales\n2024     2023\n(In millions)\nCloud    $ 100    $ 85\nOther    10    8"
        title, table = partition_page(text, "X-2024", 7)
        self.assertIsInstance(title, Title)
        self.assertIsInstance(table, Table)
        self.assertEqual(table.metadata.page_number, 7)
        self.assertEqual(table.metadata.filename, "X-2024.pdf")
        [(ids, payload)] = self.chunks(text)
        self.assertEqual(payload["kind"], "table")
        self.assertEqual(payload["section"], "Sales")
        self.assertEqual(ids[:2], [1, 4])
        self.assertIn("2024 2023\n(In millions)\nCloud $ 100 $ 85", payload["text"])

    def test_repeated_year_header_and_whole_rows(self):
        rows = [f"Region{i}    230    100" for i in range(200)]
        chunks = self.chunks("Sales\n2024     2023\n" + "\n".join(rows))
        self.assertGreater(len(chunks), 1)
        actual = []
        for ids, payload in chunks:
            self.assertLessEqual(len(ids), SIZE + 2)
            header, *part = payload["text"].splitlines()
            self.assertEqual(header, "2024 2023")
            actual.extend(part)
        self.assertEqual(actual, [" ".join(row.split()) for row in rows])

    def test_oversized_prose_and_heading_context(self):
        results = self.chunks("Sales\n" + "word " * (SIZE + 12))
        first, last = results
        self.assertEqual(len(first[0]), SIZE + 2)
        self.assertEqual(last[0][:2], [1, 4])
        self.assertEqual(last[0].count(3), OVERLAP + 13)
        self.assertEqual(last[1]["kind"], "text")

    def test_indexes_isolated_and_model_settings_shared(self):
        self.assertNotEqual(STRUCTURED.index, DENSE.index)
        self.assertNotEqual(STRUCTURED.collection, DENSE.collection)
        for field in ("files", "revision", "query_prefix", "manifest_sha256", "search",
                      "chunk_tokens", "dimensions", "pooling", "batch_size"):
            self.assertEqual(DENSE.settings[field], STRUCTURED.settings[field])
