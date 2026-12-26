from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import get_ident
import unittest
from unittest.mock import Mock, patch

import pymupdf
from fastapi.testclient import TestClient

from finlens import api
from finlens.providers import ProviderError, installed_models


SOURCE = dict(id=1, company="Apple", fiscal_year=2022, file="AAPL-2022.pdf", page=5,
              passage="Direct channels accounted for 38% of sales.", section=None)
QUESTION = {"question": "What share of Apple sales was direct?"}
KEYS = dict(OPENAI_API_KEY="private-openai", OPENAI_MODEL="gpt-test",
            ANTHROPIC_API_KEY="private-anthropic", ANTHROPIC_MODEL="claude-test")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, KEYS, clear=True))
        self.search = Mock(return_value=[SOURCE])

        @contextmanager
        def open_search():
            owner = get_ident()

            def run(question, *args):
                self.assertEqual(owner, get_ident())
                return self.search(question, *args)

            try:
                yield run
            finally:
                self.assertEqual(owner, get_ident())

        self.enterContext(patch.object(api, "open_search", open_search))
        self.enterContext(patch.object(api, "local_model"))
        self.models = self.enterContext(patch.object(api, "installed_models", return_value=["small"]))
        self.generate = self.enterContext(patch("finlens.ask.generate", return_value=('{"claims":[]}', {})))
        self.client = self.enterContext(TestClient(api.app))

    def test_health_and_search_without_generation(self):
        self.assertTrue(self.client.get("/health").json()["search_ready"])
        response = self.client.post("/search", json=QUESTION)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [
            dict(SOURCE, document_id="AAPL-2022", pdf_url="/documents/AAPL-2022/pdf#page=5")])
        self.generate.assert_not_called()
        self.models.assert_not_called()

    def test_ask_preserves_citations_and_prompt(self):
        self.generate.return_value = ('{"claims":[{"source":1,"text":"Direct share was 38%."}]}', {})
        with patch("finlens.ask.verify", side_effect=lambda q, c, s: [dict(c[0], entailment=0.9)]):
            response = self.client.post("/ask", json=dict(QUESTION, local_model="small"))
        self.assertEqual(response.status_code, 200)
        self.search.assert_called_once_with(QUESTION["question"])
        provider, _, prompt, _ = self.generate.call_args.args
        self.assertEqual((provider.name, provider.model), ("local", "small"))
        self.assertEqual(json.loads(prompt), dict(QUESTION, sources=[SOURCE]))
        report = response.json()
        self.assertEqual(report["sources"], self.client.post("/search", json=QUESTION).json()["sources"])
        [claim] = report["answers"][0]["claims"]
        self.assertEqual((claim["source"], claim["page"], claim["quote"]), (1, 5, SOURCE["passage"]))

    def test_bad_inputs_do_not_generate(self):
        for data in ({"question": " "}, {"question": "a" * 2001}, dict(QUESTION, sources=[]),
                     dict(QUESTION, provider="other"), dict(QUESTION, local_model="missing"),
                     dict(QUESTION, provider="gpt", local_model="small"), dict(QUESTION, allow_paid=1)):
            with self.subTest(data=data):
                self.assertEqual(self.client.post("/ask", json=data).status_code, 422)
        self.search.assert_not_called()
        self.search.side_effect = api.InvalidQuestion("Too many tokens")
        self.assertEqual(self.client.post("/ask", json=QUESTION).status_code, 422)
        self.generate.assert_not_called()

    def test_local_comparison_shares_one_scoped_search(self):
        self.models.return_value = ["small", "large"]
        data = dict(QUESTION, local_model="small", second_local_model="large",
                    document_ids=["AAPL-2022"])
        response = self.client.post("/ask", json=data)
        self.assertEqual(response.status_code, 200)
        self.search.assert_called_once_with(QUESTION["question"], {"AAPL-2022"})
        self.assertEqual([a["model"] for a in response.json()["answers"]], ["small", "large"])
        first, second = self.generate.call_args_list
        self.assertEqual(first.args[2], second.args[2])
        self.assertEqual([first.args[0].name, second.args[0].name], ["local", "local"])

    def test_invalid_scope_and_duplicate_models(self):
        for extra in (dict(document_ids=[]), dict(document_ids=["unlisted"]),
                      dict(second_local_model="small"),
                      dict(local_model="small", second_local_model="small")):
            self.assertEqual(self.client.post("/ask", json=dict(QUESTION, **extra)).status_code, 422)
        self.search.assert_not_called()

    def test_page_rendering_and_matching_text(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((35, 75), "Sales increased this year.")
            data = pdf.tobytes()
        doc = dict(api.DOCUMENTS["AAPL-2022"], sha256=sha256(data).hexdigest(), pages=1)
        with TemporaryDirectory() as temp, patch.object(api, "RAW", Path(temp)), \
                patch.dict(api.DOCUMENTS, {"AAPL-2022": doc}):
            (Path(temp) / doc["file"]).write_bytes(data)
            base = "/documents/AAPL-2022/pages/"
            plain = self.client.post(base+"1", json={})
            marked = self.client.post(base+"1", json={"passage": "Sales increased this year."})
            self.assertEqual(plain.headers["content-type"], "image/png")
            self.assertEqual(marked.status_code, 200)
            self.assertNotEqual(plain.content, marked.content)
            self.assertEqual(self.client.post(base+"2", json={}).status_code, 404)

    def test_ui_and_benchmark_are_served_without_private_files(self):
        self.assertIn("FinLens", self.client.get("/").text)
        self.assertEqual(self.client.get("/ui/app.js").status_code, 200)
        self.assertEqual(self.client.get("/ui/%2e%2e/eval/test.jsonl").status_code, 404)
        self.assertEqual(len(self.client.get("/evaluations").json()["retrieval"]), 8)
        replay = self.client.get("/evaluations/verifier").json()
        self.assertEqual(replay["test_replay"]["attempts"], 20)
        self.assertEqual(replay["unsupported"]["after"], 0)
        with TemporaryDirectory() as folder, patch.object(api, "ROOT", Path(folder)):
            self.assertEqual(self.client.get("/evaluations/test").status_code, 404)
            report = Path(folder) / "eval/results/phase-11.json"
            report.parent.mkdir(parents=True)
            report.write_text('{"split":"test"}', encoding="utf8")
            self.assertEqual(self.client.get("/evaluations/test").json(), {"split": "test"})
        self.assertEqual(self.client.get("/evaluations/inputs.json").status_code, 404)
        self.generate.assert_not_called()

    def test_paid_providers_need_both_permissions_even_with_keys(self):
        for enabled, consent in (("0", True), ("1", False)):
            os.environ["FINLENS_ALLOW_PAID"] = enabled
            for name in ("claude", "gpt", "compare"):
                data = dict(QUESTION, provider=name, allow_paid=consent)
                self.assertEqual(self.client.post("/ask", json=data).status_code, 403)
        self.generate.assert_not_called()
        self.search.assert_not_called()

    def test_compare_keeps_partial_results_and_does_not_leak_secrets(self):
        os.environ["FINLENS_ALLOW_PAID"] = "1"
        info = self.client.get("/models")
        self.assertTrue(info.json()["compare"])
        self.generate.side_effect = [ProviderError("unavailable"), ('{"claims":[]}', {})]
        response = self.client.post("/ask", json=dict(QUESTION, provider="compare", allow_paid=True))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("private-", response.text + info.text)
        self.assertEqual([a["status"] for a in response.json()["answers"]], ["error", "abstained"])
        self.assertEqual(self.generate.call_args_list[0].args[2], self.generate.call_args_list[1].args[2])
        self.search.assert_called_once()

    def test_provider_failure_releases_lock_and_withheld_claims_are_hidden(self):
        self.generate.side_effect = [ProviderError("offline"),
                                     ('{"claims":[{"source":4,"text":"invented"}]}', {})]
        self.assertEqual(self.client.post("/ask", json=QUESTION).status_code, 503)
        response = self.client.post("/ask", json=QUESTION)
        self.assertEqual(response.json()["answers"][0]["status"], "withheld")
        self.assertNotIn("invented", response.text)
        self.assertEqual(self.generate.call_args.args[0].model, "mistral:latest")

    def test_verifier_failure_hides_local_paths(self):
        self.generate.return_value = ('{"claims":[{"source":1,"text":"Direct share was 38%."}]}', {})
        with patch("finlens.ask.verify", side_effect=OSError("sensitive path")):
            response = self.client.post("/ask", json=QUESTION)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("sensitive path", response.text)

    def test_busy_and_unavailable(self):
        with api.app.state.generating:
            response = self.client.post("/ask", json=QUESTION)
            self.assertEqual(response.status_code, 429)
            self.assertIn("retry-after", response.headers)
            self.assertEqual(self.client.post("/search", json=QUESTION).status_code, 200)
        self.models.side_effect = ProviderError("unavailable")
        self.assertFalse(self.client.get("/models").json()["ollama_available"])
        api.app.state.verifier = False
        self.assertEqual(self.client.post("/ask", json=QUESTION).status_code, 503)
        api.app.state.search = None
        self.assertEqual(self.client.post("/search", json=QUESTION).status_code, 503)
        self.generate.assert_not_called()

    def test_pdf_is_manifest_only_and_checked(self):
        data = b"%PDF-test"
        doc = dict(api.DOCUMENTS["AAPL-2022"], sha256=sha256(data).hexdigest())
        with TemporaryDirectory() as temp, patch.object(api, "RAW", Path(temp)), \
                patch.dict(api.DOCUMENTS, {"AAPL-2022": doc}, clear=True):
            [filing] = self.client.get("/documents").json()
            url = filing["pdf_url"]
            self.assertEqual(self.client.get("/documents/unknown/pdf").status_code, 404)
            self.assertEqual(self.client.get(url).status_code, 503)
            path = Path(temp) / doc["file"]
            path.write_bytes(data)
            response = self.client.get(url, headers={"Range": "bytes=0-3"})
            self.assertEqual((response.status_code, response.content), (206, b"%PDF"))
            self.assertTrue(response.headers["content-disposition"].startswith("inline"))
            path.write_bytes(b"changed")
            self.assertEqual(self.client.get(url).status_code, 503)


class DiscoveryTests(unittest.TestCase):
    @patch("finlens.providers.HTTPConnection")
    def test_installed_models_excludes_remote(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"models": [
            {"name": "local"}, {"name": "other-cloud"}, {"name": "remote", "remote_host": "host"}]})
        self.assertEqual(installed_models(), ["local"])
        connection.return_value.request.assert_called_once_with("GET", "/api/tags")
        connection.return_value.close.assert_called_once()
