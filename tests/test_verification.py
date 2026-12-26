import unittest
from unittest.mock import Mock, patch

from finlens.ask import assess
from finlens.verification import (THRESHOLD, VerifierError, Withheld, focused_passage,
                                   original_verification, pdf_passage, verify)


def source(ref=1, company="Apple", passage="Products gross margin was 37.2%."):
    return dict(id=ref, company=company, fiscal_year=2024, file="AAPL-2024.pdf",
                page=27, section=None, passage=passage)


def claim(text, ref=1):
    return dict(source=ref, text=text)


def check(question, claims, sources, model=lambda p, c: 0.99):
    return verify(question, claims, sources, entail=model, read_page=lambda s: s["passage"])


class GroundingTests(unittest.TestCase):
    def test_focus_keeps_legal_names_dates_and_decimal_amounts(self):
        sentence = ('On June 5, 2024, we acquired Example, Inc. ("Example") '
                    'for $10.5 million in cash.')
        passage = 'Note 4. Business combinations. Example, Inc. ' + sentence + ' Other matters follow.'
        text = "Apple acquired Example on June 5, 2024 for $10.5 million."
        model = Mock(return_value=0.93)
        check("What did Apple pay for Example?", [claim(text)], [source(passage=passage)], model)
        model.assert_called_once_with("Apple FY2024 report\n" + sentence, text)

    def test_only_adjacent_unambiguous_sentences_are_used(self):
        text = "Revenue reached $12 million in 2024 and growth was 7%."
        detail = "Revenue reached $12 million in 2024. Growth was 7%."
        self.assertEqual(focused_passage(text, source(), "Background. " + detail), detail)
        for passage in [detail + " " + detail,
                        "Background. Revenue reached $12 million in 2024. Other metrics. Growth was 7%.",
                        "2023 2024\nRevenue by year. " + detail]:
            self.assertEqual(focused_passage(text, source(), passage), passage)

    def test_frozen_evaluation_and_live_verification_are_independent(self):
        sentence = "Sales rose 12% in 2024."
        passage = "Background. " + sentence + " Outlook was revised."
        model = Mock(return_value=0.97)
        def run():
            check("How did sales change?", [claim(sentence)], [source(passage=passage)], model)
            return model.call_args.args[0]
        with original_verification():
            self.assertTrue(run().endswith(passage))
        self.assertEqual(run(), "Apple FY2024 report\n" + sentence)

    def test_weak_focused_support_does_not_trigger_more_attempts(self):
        model = Mock(side_effect=[0.1, 0.99])
        with self.assertRaises(Withheld):
            check("How did sales change?", [claim("Sales rose 12%.")],
                  [source(passage="Background. Sales fell 12%. Other figures follow.")], model)
        self.assertEqual(model.call_count, 1)

    def test_focus_cannot_borrow_scale_from_another_fact(self):
        with self.assertRaises(Withheld):
            check("What were sales?", [claim("Sales were $15 billion.")],
                  [source(passage="Sales were $15 million. Assets were $15 billion.")])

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
