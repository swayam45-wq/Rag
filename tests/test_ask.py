import json
from contextlib import redirect_stdout
from io import StringIO
import os
import unittest
from unittest.mock import patch

from finlens.ask import INSTRUCTIONS, SCHEMA, anchors, answer, checked_claims, render
from finlens.providers import Provider, ProviderError, configure, generate

SOURCES = [dict(id=1, file="TEST-2024.pdf", page=8, passage="Sales rose 2% in 2024.")]
CLAIM = dict(text="Sales grew by 2%.", source=1)
CONTENT = json.dumps({"claims": [CLAIM]})
KEYS = dict(OPENAI_API_KEY="fake-gpt-key", OPENAI_MODEL="gpt-test",
            ANTHROPIC_API_KEY="fake-claude-key", ANTHROPIC_MODEL="claude-test")


class CitationTests(unittest.TestCase):
    def test_figure_matching_keeps_percentages_and_models_distinct(self):
        self.assertEqual(anchors("FY2024 H100 $1,234.5 and 23 %"), {"2024", "h100", "1234.5", "23%"})
        for text in ("Sales rose 20%.", "Sales rose 2 billion."):
            with self.assertRaises(ProviderError):
                checked_claims(json.dumps({"claims": [dict(text=text, source=1)]}), SOURCES)

    def test_source_correction_is_unique_and_limited_to_same_company(self):
        old = dict(id=1, company="Example", fiscal_year=2022,
                   file="EX-2022.pdf", page=4, passage="X1 improved 40%.")
        new = dict(id=2, company="Example", fiscal_year=2023,
                   file="EX-2023.pdf", page=3, passage="X2 improved 30% compared to X1.")
        content = json.dumps({"claims": [dict(text="X2 improved 30% in 2023.", source=1)]})
        [result] = checked_claims(content, [old, new])
        self.assertEqual((result["source"], result["corrected_from"], result["page"]), (2, 1, 3))
        for candidates in ([old, new, {**new, "id": 3}], [old, {**new, "company": "Other"}]):
            with self.assertRaises(ProviderError):
                checked_claims(content, candidates)

    def test_prose_abstention_is_not_a_cited_fact(self):
        refusal = dict(text="The financial report does not provide that figure.", source=1)
        self.assertEqual(checked_claims(json.dumps({"claims": [refusal]}), SOURCES), [])
        self.assertEqual(checked_claims(json.dumps({"claims": [CLAIM, refusal]}), SOURCES), [])

    def test_repeated_reference_printed_once_with_pdf_link(self):
        claims = checked_claims(json.dumps({"claims": [CLAIM, CLAIM]}), SOURCES)
        output = StringIO()
        with redirect_stdout(output):
            render({"answers": [dict(provider="local", model="test", generation_ms=2,
                                     status="answered", claims=claims)]})
        self.assertEqual(output.getvalue().count("TEST-2024.pdf#page=8"), 1)
        self.assertIn("Sales grew by 2%. [1]", output.getvalue())

    def test_resolves_page_and_passage_from_index(self):
        self.assertEqual(checked_claims(CONTENT, SOURCES),
                         [{**CLAIM, "file": "TEST-2024.pdf", "page": 8,
                           "quote": "Sales rose 2% in 2024."}])
        self.assertEqual(checked_claims('{"claims":[]}', SOURCES), [])

    def test_malformed_or_unsupported_claim_blocks_response(self):
        for invalid in (dict(source=True), dict(source=0), dict(source=99), dict(page=7),
                        dict(quote="invented"), dict(text=" "), dict(text=None)):
            with self.subTest(invalid=invalid), self.assertRaises(ProviderError):
                checked_claims(json.dumps({"claims": [CLAIM, {**CLAIM, **invalid}]}), SOURCES)
        for content in ("not json", "null", '{"claims":{}}', '{"answer":"no citation"}'):
            with self.assertRaises(ProviderError):
                checked_claims(content, SOURCES)


class ProviderTests(unittest.TestCase):
    @patch.dict(os.environ, KEYS, clear=True)
    def test_paid_access_is_opt_in_even_with_keys(self):
        self.assertEqual(configure(), [Provider("local", "mistral:latest")])
        for name in ("gpt", "claude", "compare"):
            with self.assertRaises(ProviderError):
                configure(name)
        self.assertNotIn("fake-gpt-key", repr(configure("gpt", True)))
        del os.environ["OPENAI_API_KEY"]
        with self.assertRaises(ProviderError):
            configure("compare", True)

    @patch("finlens.providers.post")
    def test_local_never_falls_back(self, post):
        post.return_value = {"remote_host": "example.org", "model_info": {"key": "val"}}
        with self.assertRaises(ProviderError):
            generate(Provider("local", "example"), INSTRUCTIONS, "prompt", SCHEMA)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[:2], ("127.0.0.1:11434", "/api/show"))

    @patch("finlens.providers.post")
    def test_ollama_adapter(self, post):
        post.side_effect = [{"model_info": {"key": "value"}},
                            {"message": {"content": CONTENT}, "done": True,
                             "prompt_eval_count": 17, "eval_count": 8}]
        text, usage = generate(Provider("local", "example"), INSTRUCTIONS, "prompt", SCHEMA)
        self.assertEqual(text, CONTENT)
        self.assertEqual(usage, dict(input_tokens=17, output_tokens=8))
        self.assertEqual(post.call_args.args[:2], ("127.0.0.1:11434", "/api/chat"))
        self.assertEqual(post.call_args.args[2]["format"], SCHEMA)

    @patch.dict(os.environ, KEYS, clear=True)
    @patch("finlens.ask.evidence", return_value=SOURCES)
    @patch("finlens.providers.post")
    def test_compare_same_evidence_and_instructions(self, post, evidence):
        post.side_effect = [
            {"stop_reason": "end_turn", "content": [{"type": "text", "text": CONTENT}]},
            {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": CONTENT}]}]},
        ]
        with patch("finlens.ask.verify", side_effect=lambda question, claims, sources: claims) as gate:
            report = answer("Question?", configure("compare", True))
            self.assertEqual(gate.call_count, 2)
        evidence.assert_called_once_with("Question?")
        claude, gpt = [call.args for call in post.call_args_list]
        self.assertEqual(claude[:2], ("api.anthropic.com", "/v1/messages"))
        self.assertEqual(gpt[:2], ("api.openai.com", "/v1/responses"))
        self.assertEqual(claude[2]["system"], gpt[2]["instructions"])
        self.assertEqual(claude[2]["messages"][0]["content"], gpt[2]["input"])
        self.assertEqual(claude[2]["max_tokens"], gpt[2]["max_output_tokens"])
        self.assertEqual(claude[2]["output_config"]["format"]["schema"],
                         gpt[2]["text"]["format"]["schema"])
        self.assertEqual([a["status"] for a in report["answers"]], ["answered", "answered"])
        self.assertNotIn("fake-", json.dumps(report))

    @patch("finlens.ask.evidence", return_value=SOURCES)
    @patch("finlens.ask.generate")
    def test_error_does_not_hide_other_provider_or_trigger_retries(self, generate_mock, evidence):
        generate_mock.side_effect = [ProviderError("unavailable"), ('{"claims":[]}', {})]
        result = answer("Question?", [Provider("claude", "a"), Provider("gpt", "b")])
        self.assertEqual([a["status"] for a in result["answers"]], ["error", "abstained"])
        self.assertEqual(generate_mock.call_count, 2)
