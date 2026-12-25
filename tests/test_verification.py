import unittest
from unittest.mock import Mock, patch

from finlens.ask import assess
from finlens.verification import THRESHOLD, VerifierError, Withheld, focused_passage, pdf_passage, verify


def source(ref=1, company="Apple", passage="Products gross margin was 37.2%."):
    return dict(id=ref, company=company, fiscal_year=2024, file="AAPL-2024.pdf",
                page=27, section=None, passage=passage)


def claim(text, ref=1):
    return dict(source=ref, text=text)


def check(question, claims, sources, model=lambda p, c: 0.99):
    return verify(question, claims, sources, entail=model, read_page=lambda s: s["passage"])


class GroundingTests(unittest.TestCase):
    def test_focus_requires_unique_supporting_sentence(self):
        text = "X2 improved by 30% compared with X1."
        detail = "We measured X2 at 30% above X1."
        self.assertEqual(focused_passage(text, source(), "Context. " + detail), detail)
        for passage in (detail + " " + detail, "X2 rose 30%. X1 launched."):
            self.assertEqual(focused_passage(text, source(), passage), passage)

    def test_real_number_wrong_product(self):
        with self.assertRaises(Withheld):
            check("What was Apple's FY2024 iPhone margin?",
                  [claim("Apple's gross margin was 37.2%.")], [source()])

    def test_different_issuer_or_filing(self):
        for question, sentence in [
            ("What did Apple report?", "Microsoft reported 37.2%."),
            ("What was Apple's margin in FY2023?", "Products gross margin was 37.2%."),
            ("Compare Apple and Amazon.", "Apple reported 37.2%."),
        ]:
            with self.subTest(question=question), self.assertRaises(Withheld):
                check(question, [claim(sentence)], [source()])

    def test_unit_and_sign_swaps(self):
        for sentence in ["Revenue was $15 billion.", "Revenue was -$15 million."]:
            with self.subTest(sentence=sentence), self.assertRaises(Withheld):
                check("What was revenue?", [claim(sentence)],
                      [source(passage="Revenue was $15 million.")])

    def test_all_claims_must_pass(self):
        model = Mock(side_effect=[0.99, THRESHOLD - 0.01])
        with self.assertRaises(Withheld):
            check("What was revenue?", [claim("Revenue rose."), claim("Revenue fell.")],
                  [source(passage="Revenue rose.")], model)
        self.assertEqual(model.call_count, 2)

    def test_entailment_order_and_multi_source_coverage(self):
        model = Mock(return_value=THRESHOLD)
        results = check("Compare Apple and Amazon in FY2024.",
                        [claim("Apple reported growth."), claim("Amazon reported growth.", 2)],
                        [source(passage="We reported growth."),
                         source(2, "Amazon", "We reported growth.")], model)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["entailment"], THRESHOLD)
        self.assertEqual(model.call_args.args,
                         ("Amazon FY2024 report\nWe reported growth.", "Amazon reported growth."))

    def test_invalid_file_or_page(self):
        for changes in [dict(file="unknown.pdf"), dict(company="Microsoft"),
                        dict(page=0), dict(page=99999)]:
            with self.subTest(changes=changes), self.assertRaises(Withheld):
                pdf_passage({**source(), **changes})

    def test_failures_are_separate_from_abstentions(self):
        empty = assess("Question?", '{"claims":[]}', [source()])
        self.assertEqual(empty["status"], "abstained")
        invalid = assess("Question?", '{"claims":[{"text":"Made up","source":99}]}', [source()])
        self.assertEqual(invalid["status"], "withheld")
        self.assertEqual(invalid["claims"], [])
        with patch("finlens.ask.verify", side_effect=VerifierError("offline")):
            failed = assess("Question?", '{"claims":[{"text":"Some text","source":1}]}', [source()])
        self.assertEqual(failed["status"], "error")
