# FinLens

[**Try the demo**](https://finlens-filings.vercel.app/) · [**Documentation**](docs/README.md) · [Quickstart](docs/quickstart.md) · [Architecture](docs/architecture.md) · [API](docs/api.md) · [Evaluation](docs/evaluation.md)

FinLens searches 1,587 pages of annual reports from Apple, Amazon, Alphabet, Microsoft and NVIDIA for FY2022–FY2024. The public demo finds passages, links to the original filings and can draft cited answers on your device. The local app checks each claim against its cited PDF page and runs without API keys by default.

![FinLens research workspace showing the filing selector, model controls and suggested questions](docs/research-workspace.jpg)

## Phase 13 · Guided walkthrough

The revenue ticker shows annual revenue in billions of US dollars and year-over-year growth for FY2023 or FY2024. Select a ticker to open the highlighted statement in the company’s FY2024 report. Each statement includes FY2022–FY2024, so the build checks all three amounts before computing the changes. The candlestick art is illustrative. FinLens does not stream stock prices.

The [landing page](https://finlens-filings.vercel.app/) follows three sample questions from a filing search to the original source page. **See how it works** plays a short walkthrough. Choose Apple, Microsoft or NVIDIA to switch examples. **Try in app** runs the selected search against the filing. The build checks each sample quotation against the extracted page.

Open the [research app](https://finlens-filings.vercel.app/app) directly to skip the introduction. You can also go straight to the [filing library](https://finlens-filings.vercel.app/app#library), [model picker](https://finlens-filings.vercel.app/app#models) or [evaluation](https://finlens-filings.vercel.app/app#metrics).

## Phase 12 · Public browser demo

Search the same 15 filings in the [browser demo](https://finlens-filings.vercel.app/app). Try “Microsoft Activision Blizzard purchase price FY2024” and open the result on page 79. The reader displays extracted text and links to the publisher’s PDF. Check the PDF for table layout and units.

The first search downloads a static index with page text and compact vectors. A web worker combines BM25 with 64-dimensional latent semantic analysis, fuses page rankings, and selects matching passages. Searches and history stay in the current tab. The public edition runs on Vercel Hobby and uses no inference API. The evaluation screens describe the full local pipeline, which uses BGE, Qdrant, a cross-encoder reranker and optional model generation.

### Try a browser model

Select **Choose model** under the question box. On a device with WebGPU, load **SmolLM2** (about 220 MB) or **Qwen 2.5** (about 310 MB). Both run on your GPU without an API key. The first load fetches model files from Hugging Face and GitHub. The browser may cache them across visits.

Ask “What share of Apple’s FY2022 sales came from direct channels?” Open the numbered citation to check **38%** on page 5. Browser drafts can misread figures or units. Switch back to **Search only** to release the model and browse passages directly.

### Rebuild the static site

After [preparing the corpus](#reproduce-the-data) and installing the app requirements, run these commands from the project root.

```powershell
npm install --prefix .local/webgpu-deps --ignore-scripts @mlc-ai/web-llm@0.2.89
.\.venv\Scripts\python.exe scripts/build_demo.py
.\.venv\Scripts\python.exe -m http.server 8092 --bind 127.0.0.1 --directory .local/finlens-filings
```

Open [the static preview](http://127.0.0.1:8092/). The build verifies every source PDF against the manifest. Its output contains the UI assets, extracted filing text, search vectors, published evaluation reports and hosting configuration. Deploy only the generated directory as a static site at the domain root. The public project uses a separate upload, so pushing the Python repository does not update it.

## Phase 11 · Held-out evaluation

On ten questions reserved for the final test, structured hybrid search retrieved every required filing for **5/10**. Reranking the same search raised that to **8/10**. The order reversed from development, so the app keeps its original search settings.

Both models used the original passages. In the frozen run, verification blocked all 20 drafts, including several supported answers. See the [evaluation report](eval/results/phase-11.md), [question-level results](eval/results/phase-11.json) and [frozen settings](eval/phase-11-lock.json).

### Current verifier

The updated verifier accepted **7 of the same 20 drafts**, including both models’ answers about Apple’s fiscal calendar and Microsoft’s Activision Blizzard acquisition. It retained all four positive controls and displayed none of the ten responses to unsupported questions. These are [replayed decisions](eval/results/verifier-replay.json) on known cases. A new question set is needed to estimate accuracy. Some accepted answers remain incomplete, and the verifier still rejects calculations absent from the cited passage.

When one sentence or two adjacent sentences contain the claim’s figures, names and matching terms, the verifier uses that span to reduce distractions. Ambiguous matches keep the wider context. PDF, issuer, period, unit and citation checks still apply to every claim. The entailment threshold remains 0.75. The original implementation remains in `finlens/verification_v1.py` for the locked benchmark.

To replay both versions locally after collecting the Phase 8 pilot and Phase 11 generations, run `.\.venv\Scripts\python.exe -m finlens.replay_verifier`. It reuses identical model outputs and source passages, checks the original decisions against the published reports, then writes `.local/verifier-replay.json` without generating new answers.

**Audit the saved results.** Install the [isolated Ragas environment](#reproduce-retrieval-scores), then run the following command. It recomputes page metrics, checks model pairing and verifies outcome totals and score averages. It needs neither model weights nor PDF downloads. Repeating the judgments themselves requires the private run cache or fresh inference.

~~~powershell
.\.local\metrics-env\Scripts\python.exe -m finlens.phase11_score --audit eval/results/phase-11.json
~~~

**Repeat the full run locally.** Prepare [both indexes](#reproduce-phase-3), the [verifier and local model](#phase-6--ask-a-question), the [reranker](#phase-5--local-cross-encoder-reranking) and the isolated Ragas environment. Ollama must have the exact local weights recorded in the lock for `mistral:latest`, `llama3:latest` and `qwen3:8b`. The lock also pins retrieval settings including SQLite 3.50.4. A changed tag, runtime or source file may prevent a comparable run. Keep the original lock intact.

~~~powershell
ollama list
.\scripts\phase11.ps1
~~~

The script runs `finlens.final_eval` stages `rank`, `collect` and `export`, then scores them in Python 3.11, checks an offline replay byte for byte and audits the report. Use `-ReuseRankings` to resume after the ranking stage. The benchmark snapshots completed indexes for reading. Avoid rebuilding indexes during the run. Raw drafts, passages, vectors and judge responses stay under ignored `.local/` directories. New reports go to `.local/phase-11/report.json` and leave published results intact. Only local Ollama models run. GPT and Claude remain optional in the app.

## Phase 10 · Research workspace

After the [local setup](#phase-9--local-fastapi-backend), start the server from the repository root and open [FinLens](http://127.0.0.1:8000/).

```powershell
.\.venv\Scripts\python.exe -m uvicorn finlens.api:app --host 127.0.0.1 --port 8000
```

FastAPI serves the app, fonts and icons from `web/`. No Node installation or frontend build is required. [Asset credits](web/assets/NOTICE.txt) are included.

**Try a question.** Expand the Apple example to preview matching passages in the FY2022 filing. Select the question itself to edit it, then press Enter to ask. Shift + Enter adds a line. Each question runs a fresh search. Chat history stays in the current tab until reload.

**Check the answer.** Search results appear while the model works. The final view separates cited pages from other matches. Select a citation to open the PDF, use the arrow keys to turn pages or copy an answer with its original filing URLs. Highlighting shows text matches. Check the full passage for context, especially for tables.

**Change the scope.** Select filings in the composer or filter the library by company and year. The API accepts a nonempty `document_ids` array on search and ask. It filters the combined ranking before selecting up to five pages.

**Choose a model.** Search only skips generation. Compare models runs two installed models on the same passages in sequence. The request supplies `local_model` and `second_local_model`. GPT and Claude both require the [hosted provider settings](#optional-hosted-models) and confirmation before each paid request.

**Inspect the benchmark.** Open Evaluation results to compare eight search configurations. Switch between ten held-out questions and twenty development questions. Check the outcome for each test case or open the development pilot’s Apple example to inspect both answers against the original page. Viewing the reports runs no inference.

## Phase 9 · Local FastAPI backend

Complete the [corpus setup](#reproduce-the-data) and [Phase 6 setup](#phase-6--ask-a-question) once. From the repository root, install the API dependencies and start one server worker.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn finlens.api:app --host 127.0.0.1 --port 8000
```

Open the [interactive API docs](http://127.0.0.1:8000/docs) or use a second PowerShell window. The docs UI loads assets from a CDN. The local API itself works offline after setup.

```powershell
$api = 'http://127.0.0.1:8000'
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/models"
$body = @{ question = 'How did Graviton4 compare with Graviton3 on compute performance and memory bandwidth according to Amazon in 2023?' } | ConvertTo-Json
$hits = Invoke-RestMethod "$api/search" -Method Post -ContentType 'application/json' -Body $body
$hits.sources | Select-Object id, file, page, pdf_url
$report = Invoke-RestMethod "$api/ask" -Method Post -ContentType 'application/json' -Body $body
$report.answers | ConvertTo-Json -Depth 6
```

| Route | Response |
| --- | --- |
| `GET /health` | Readiness of the structured index and verifier, plus the manifest document count |
| `GET /models` | Ollama availability, installed model names, default model and hosted configuration flags |
| `GET /documents` | The 15 filings with issuer, year, page count, public URL and local PDF URL |
| `GET /documents/{document_id}/pdf` | Checksum-verified PDF with byte-range support for viewers |
| `POST /documents/{document_id}/pages/{page}` | PNG preview of one physical page. Send `{}` or supply a `passage` to highlight |
| `GET /evaluations` | Published Phase 8 report in JSON |
| `GET /evaluations/test` | Published Phase 11 report in JSON, with per-question retrieval and model outcomes |
| `GET /evaluations/verifier` | Original and updated decisions on the same cached drafts, without draft text |
| `POST /search` | Five distinct pages ranked by structured hybrid search, without model generation |
| `POST /ask` | The same sources plus each model's status, claims, citation IDs, timing and available token counts |

Each claim's `source` matches an `id` in that response's `sources`. Use the matching `pdf_url`, such as `/documents/AMZN-2023/pdf#page=3`, to open the physical page. Retrieved passages are candidates. Display only claims with status `answered`. Preserve the distinction between `abstained`, `withheld` and `error`.

**Local inference is the default.** Omit `provider` to use Ollama. To choose a different installed model, add `"local_model": "llama3:latest"` to the ask request. The [optional hosted providers](#optional-hosted-models) require their environment variables, server-side `FINLENS_ALLOW_PAID=1`, and a request with `"allow_paid": true` and `provider` set to `gpt`, `claude` or `compare`. Leave the server flag unset for zero API charges. The API never accepts keys in request bodies.

The local server holds the Qdrant directory lock while running. Stop it with Ctrl+C before indexing or running a CLI command that opens the same collection. Search uses a dedicated thread and remains available during generation. Run this unauthenticated API on loopback only.

- **403** indicates missing hosted consent. **422** indicates invalid input, including questions exceeding 2,000 characters or the encoder's 512-token budget.
- **429** means another answer is in progress. Wait at least the number of seconds in `Retry-After` before retrying.
- **503** indicates an unavailable dependency or failure of every requested model. A comparison with one working provider returns **200** with both outcomes. After preparing a missing index or verifier, restart the server.

## Phase 8 · Offline Ragas evaluation

Structured hybrid search recovered **82.5% of required evidence** on average across 20 development questions. The [evaluation report](eval/results/phase-8.md) compares all eight search configurations and shows where two local models gave different answers with the same citations.

### Reproduce retrieval scores

Run these commands from the repository root. The scorer uses Python 3.11 in a separate environment to keep the Ragas dependencies isolated from the app. The eight saved rankings are enough for this step. You can skip the PDF downloads, indexing and Ollama setup.

~~~powershell
py -3.11 -m venv .local\metrics-env
.\.local\metrics-env\Scripts\python.exe -m pip install -r requirements-eval.txt
.\.local\metrics-env\Scripts\python.exe -m finlens.ragas_eval --retrieval-only
~~~

### Compare local answers

Complete the [Phase 6 setup](#phase-6--ask-a-question) first. Check that Ollama has both local models installed. The benchmark uses Mistral and Llama 3, with no hosted inference or API keys.

~~~powershell
ollama list
# Only if missing (multi-GB download)
ollama pull llama3:latest
.\.venv\Scripts\python.exe -m finlens.benchmark
.\.venv\Scripts\python.exe -m finlens.benchmark --export
.\.local\metrics-env\Scripts\python.exe -m finlens.ragas_eval
~~~

The default pilot covers two answerable questions and five unsupported ones. Add `--full` to **both** benchmark commands to use all 20 development questions plus the five unsupported cases. This can take hours on CPU. Neither mode reads the held-out split.

Collection reuses matching Phase 7 responses when available. Rerun collection to retry failures, then export again. Export verifies the answers and prepares local BGE embeddings. The scorer writes `.local/phase-8.json` by default. Use `--output` to save separate runs. The raw cache lives under `.local/benchmark/` and stays out of Git.

## Phase 7 · Verify claims before displaying them

The [local DeBERTa verifier](https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall/tree/a150876415327c80daeff35ca6f68f5ed8cf5c24) uses checksum-pinned ONNX weights. Run the setup below once. Verification then runs locally for all three providers.

The app checks the PDF checksum, reconstructs the passage from the cited page, checks named subjects, company coverage, fiscal years and numeric scales, then evaluates each claim against the passage using natural language inference. For product comparisons, a unique sentence containing the product codes and figures can be used to reduce distracting context. The entailment threshold of 0.75 is a heuristic, not a calibrated probability of factual correctness.

The output distinguishes `answered`, `abstained` (the generator declined), `withheld` (a claim failed verification) and `error` (execution failed). A supported answer can still omit part of a question. Capitalization heuristics, unit conversions, table headings and paraphrases can cause mistakes.

### Local hallucination checks

```powershell
.\.venv\Scripts\python.exe -m finlens.verify_eval --collect
.\.venv\Scripts\python.exe -m finlens.verify_eval --retry
.\.venv\Scripts\python.exe -m finlens.verify_eval
```

Collection uses local Ollama with five unsupported questions and two development controls. Only the question and retrieved sources enter the prompt. Retry regenerates missing or failed calls. Without flags the command replays cached responses, comparing the previous citation checks against the new verifier on identical outputs. Raw responses stay under the ignored `.local/verification/` directory. See the [saved regression results](eval/results/phase-7.json). Phase 7 excluded the held-out questions.

In the saved local run, Mistral abstained on two unsupported questions and verification blocked the other three. Both answerable controls passed, although FL-001 returned only the direct-sales share and missed the indirect share. This is a development regression check, not an estimate of general accuracy. FL-016 required a retry following an Ollama upgrade. Its elapsed time was anomalous and should not be used for latency comparisons.

## Phase 6 · Ask a question

Set up the [PDF corpus](#reproduce-the-data) and [Ollama](https://ollama.com/download). The CLI uses the local Mistral model and the structured hybrid index. In PowerShell, run the following from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method hybrid index
.\.venv\Scripts\python.exe -m finlens.verification
ollama list
# Only needed if mistral:latest is missing (a multi-GB download)
ollama pull mistral:latest
.\.venv\Scripts\python.exe -m finlens.ask "How did Graviton4 compare with Graviton3 on compute performance and memory bandwidth according to Amazon in 2023?"
```

With the index and model installed, queries work offline. Run Ollama on `127.0.0.1:11434`. Set `OLLAMA_MODEL` to choose another locally installed chat model that supports JSON schema output. Inference uses a 4,096-token context and requests model unloading after each answer to limit idle memory. CPU generation can take minutes.

The CLI retrieves the winning passage from each of five distinct pages, then sends the question and passages to the selected model. It resolves each cited ID to the indexed passage, filename and one-based PDF page. The output includes a local PDF link. Empty claims and recognized statements of missing evidence produce an abstention. Unknown IDs or malformed answers are withheld as errors.

The app checks literal numbers, percentages and alphanumeric product codes against the passage and fiscal year. If an existing ID fails this check, the app can correct it only when a product code and a non-year figure match exactly one other retrieved passage from the same company. The CLI flags the correction and JSON retains the model's original ID in `corrected_from`. Otherwise the answer is withheld. These checks can reject derived figures and do not establish semantic accuracy. Verify the wording, reporting period and units against the PDF.

Add `--json` to include the retrieved passages, per-provider status, claims, token counts when available and elapsed generation time. Generation time excludes retrieval. The retrieval benchmark remains independent of generation.

### Optional hosted models

**For zero API charges, use the default local mode.** Hosted calls send the question and retrieved excerpts to the named provider and can cost money. They require both an explicit provider selection and `--allow-paid`. Keys alone do not enable them. No provider runs as an automatic fallback.

| Provider selection | Required environment variables |
| --- | --- |
| `--provider claude` | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` |
| `--provider gpt` | `OPENAI_API_KEY`, `OPENAI_MODEL` |
| `--provider compare` | Both pairs |

Choose models that support [Claude structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs/raw-json-schema) or [GPT structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs). Set credentials in the process environment. Comparison runs both adapters sequentially on the same retrieved input, instructions, schema and output budget. Results are labeled separately, including provider failures. Hosted adapters were tested with simulated responses only.

## Phase 5 · Local cross-encoder reranking

The [reranking benchmark](eval/results/phase-5.md) measures candidate coverage and compares the same 20 development questions before and after reranking. For structured passages, first-page accuracy rose from 35% to 45%, but complete evidence in the top five fell from 80% to 70%. For questions that need several sources, we recommend `--pipeline structured --method hybrid`. Reranking is opt-in. Existing CLI defaults are unchanged.

After [setting up the corpus](#reproduce-the-data), run these commands from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method rerank index
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method rerank search "What does Alphabet say about TPUs in 2024?"
foreach ($pipeline in 'dense','structured') {
    .\.venv\Scripts\python.exe -m finlens.baseline --pipeline $pipeline --method rerank index
    .\.venv\Scripts\python.exe -m finlens.baseline --pipeline $pipeline --method rerank evaluate
}
.\.venv\Scripts\python.exe -m finlens.compare eval/results/structured-hybrid-v1-dev.json .local/structured-rerank-dev.json
```

The first reranked run downloads and verifies a pinned [MiniLM-L6-v2 ONNX model](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/tree/233902d25c440f23af6f7d6e94d2946bac0bee0a) and tokenizer under `.local/minilm/`. Existing Qdrant and BM25 indexes are reused. Subsequent runs work offline. The quantized model runs on CPU in batches of eight.

The model sees the question paired with the winning passage from each of the first 50 distinct hybrid pages. Company and fiscal year come from the manifest. A detected section heading is prepended when missing. Pairs are limited to 512 tokens, truncating the passage side. Higher logits rank first. They are not probabilities. The search output includes each page's original hybrid rank.

Evaluation stores the pre-reranking ranks of the required pages and checks whether all reference excerpts are present in the eligible passage texts. It excludes added headings and document labels from the excerpt check. The untouched tail preserves full-ranking MRR.

## Phase 4 · Hybrid retrieval

The [six-run benchmark](eval/results/phase-4.md) uses the same 20 development questions across both passage types. Hybrid search reached **85% Hit@5** on both. Structured hybrid returned every required filing for **16/20** questions. Fixed-window hybrid had the highest first-page accuracy at **9/20**. Retrieving both sides of a comparison remains difficult.

### Try a search

After [setting up the PDFs](#reproduce-the-data), run the following in PowerShell. Existing Phase 2 and 3 indexes are reused. SQLite FTS5 comes with the tested Python installation.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method hybrid index
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method hybrid search "What does Alphabet say about TPUs in 2024?"
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method bm25 search "Graviton4"
```

- `--pipeline dense` selects the original fixed windows. `--pipeline structured` selects heading-aware passages. The legacy name `dense` here refers to Phase 2 chunking.
- `--method dense`, `--method bm25` and `--method hybrid` select retrieval independently. Omitting both flags preserves the Phase 2 default.
- Hybrid results include the contributing chunk ranks and fused score, followed by the source passage. An unmatched keyword rank contributes zero. Scores are only comparable within a method.

### Mechanics

SQLite FTS5 indexes the texts from Qdrant under the same integer chunk IDs. A detected heading is included once when absent from the start of the passage. Metadata, labels and filenames are excluded from keyword matching. The local database is cached beside each Qdrant index and rebuilt when the index completion marker changes.

BM25 uses FTS5's default parameters (k1 = 1.2, b = 0.75). Text normalization handles English possessives, thousands separators and fiscal years such as FY2024. Queries use distinct literal terms joined with OR after removing common question words. Only matching chunks receive keyword ranks. A query with no lexical matches returns no BM25 hits.

Hybrid search adds `1 / (60 + rank)` for each available one-based chunk rank. Both lists have equal weight. All cosine hits and all keyword matches participate. Fused ties use ascending chunk ID. The best chunk per document-page pair determines its page rank. No reranker or generation model is used.

### Reproduce all six runs

```powershell
foreach ($pipeline in 'dense','structured') {
    .\.venv\Scripts\python.exe -m finlens.baseline --pipeline $pipeline --method hybrid index
    foreach ($method in 'dense','bm25','hybrid') {
        .\.venv\Scripts\python.exe -m finlens.baseline --pipeline $pipeline --method $method evaluate
    }
}
.\.venv\Scripts\python.exe -m finlens.compare .local/structured-dev.json .local/structured-hybrid-dev.json
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Reports go to `.local/` unless an explicit `--output` path is supplied. The original dense reports have no method suffix. The other runs use `-bm25-dev.json` or `-hybrid-dev.json`.

## Structure-aware retrieval

The [Phase 3 comparison](eval/results/phase-3.md) and [per-question rankings](eval/results/structured-v1-dev.json) cover the same 20 development questions as Phase 2. Both runs used the same PDF checksums, encoder, cosine search and page scoring. The held-out split was excluded.

| Measure | Fixed windows | Structure-aware |
| --- | ---: | ---: |
| Hit@1 | 6/20 | 6/20 |
| Hit@5 | 15/20 | 16/20 |
| All evidence groups in top five | 13/20 | 15/20 |
| All reference excerpts in selected passages | 12/20 | 11/20 |
| Both filings for comparisons | 1/4 | 1/4 |
| Mean reciprocal rank | 0.4838 | 0.4869 |
| Median full ranking in paired run | 104.5 ms | 226.2 ms |

The structured index covers the same 1,582 searchable pages. It contains 8,760 text chunks and 2,864 table chunks. Of those 11,624 chunks, 9,637 have a detected section. The original baseline produced 5,476 chunks. The times above are from sequential reruns on one machine. Full ranking includes returning every hit to Python.

**Interpretation.** FL-004 and FL-014 gained labeled hits while FL-025 lost one. Both gains involve the missing labels documented in [label review](#label-review). Counting those two additional pages in a separate sensitivity check gives 17/20 for fixed windows and 16/20 for structure-aware retrieval. The saved scores use unchanged labels. This small experiment does not establish a clear winner.

Page coverage also hides passage selection errors. For FL-022 the structured run ranked the right page first but selected a sentence about the change in YouTube ad revenue instead of the row containing both annual totals. For FL-004 the winning passage contains the charge amount but begins partway through the labeled quote. Keep the fixed-window control when testing hybrid search.

### Reproduce Phase 3

Use the [corpus setup](#reproduce-the-data) and install the current `requirements.txt` once. If you have the Phase 2 checkout, the same PDFs, BGE model and vector index can be reused.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured index
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured search "What were Apple's gross margins by category in FY2024?"
.\.venv\Scripts\python.exe -m finlens.baseline index
.\.venv\Scripts\python.exe -m finlens.baseline evaluate
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured evaluate
.\.venv\Scripts\python.exe -m finlens.compare .local/dense-dev.json .local/structured-dev.json
```

Omit `--pipeline structured` to run the original dense baseline. The two collections have separate directories under `.local/`. The comparison command checks the split, label and corpus fingerprints before comparing results. Use `--output` to save a report.

Both evaluation commands also check the five winning passage texts against the reference excerpts **after** ranking. Each required filing must supply one accepted page whose winning passage contains every excerpt for that page, with whitespace collapsed. Section metadata is excluded. This strict diagnostic can miss paraphrases and split evidence. It is separate from page accuracy and is absent from the original Phase 2 snapshot.

### How a PDF page becomes passages

1. PyMuPDF extracts sorted page text with horizontal spacing. A local parser maps short heading-like lines, prose and aligned numeric rows to Unstructured `Title`, `NarrativeText` and `Table` elements. It removes a leading table-of-contents line and a trailing standalone page number on multi-line pages.
2. Unstructured's `chunk_by_title` starts new sections at headings and isolates tables. Each call receives one page. The BGE tokenizer enforces the same 256-token budget as Phase 2.
3. Prose windows overlap by 32 tokens within a section. When a passage lacks its heading, up to 48 heading tokens are included within the embedding budget. The passage text and detected section are available separately.
4. Tables split between rows where possible. A first row containing at least two years repeats on later chunks when it fits. Oversized rows fall back to overlapping token windows. The table text keeps line breaks for inspection.
5. Payloads include document ID, one-based PDF page, zero-based chunk index within that page, type, section and passage. The section is empty when the page has no preceding detected heading. No year, company or label filters enter retrieval.

This approach uses Unstructured's element and chunking APIs with a custom PyMuPDF layout parser. It does not run OCR or a visual table model. Irregularly spaced columns, wrapped rows, multi-line headers and titles carried over from the previous page can lose context. Always check the PDF when interpreting a number.

## First untuned run

The [saved development report](eval/results/dense-v1-dev.json) records every top-five page list, score, evidence-group rank, latency and configuration. A second run reproduced every top-five ranking and group rank. No held-out questions were used.

| Metric | Dense baseline |
| --- | ---: |
| First page matches | 6/20 (30%) |
| At least one labeled page in top five | 15/20 (75%) |
| All required groups in top five | 13/20 (65%) |
| Both filings in top five for comparisons | 1/4 (25%) |
| Mean reciprocal rank | 0.4838 |
| Median full-ranking time on the development machine | 70.9 ms |

The index contains 5,476 chunks from 1,582 pages across 15 PDFs. Five trailing pages produced no tokens. The report lists them under `index.empty_pages`.

Comparisons exposed a gap between finding one relevant filing and finding both. For FL-025, Apple ranked first but Microsoft's first labeled page ranked 37th. For FL-026, Alphabet ranked fifth while Amazon ranked 59th.

### Label review

Reviewing the misses uncovered two additional supporting pages in the requested filings. They remain outside the frozen scores above. Review these candidates with the other retrieval methods before versioning the labels and rescoring all runs.

| Question | Additional PDF page | Rank | Support |
| --- | --- | ---: | --- |
| FL-004 | GOOG-2023 p. 77 | 2 | The workforce reduction note reports the 2023 severance total. |
| FL-014 | MSFT-2023 p. 97 | 4 | The cloud revenue note names the qualifying portions of Office 365 and LinkedIn. |

## Run dense retrieval

After setting up the corpus below, run these commands from the repository root in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m finlens.baseline index
.\.venv\Scripts\python.exe -m finlens.baseline search "What did Alphabet spend on employee severance in 2023?"
.\.venv\Scripts\python.exe -m finlens.baseline evaluate
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The first index build downloads the [quantized ONNX export of BGE-small-en-v1.5](https://huggingface.co/Xenova/bge-small-en-v1.5/tree/ea104dacec62c0de699686887e3f920caeb4f3e3) and verifies both model and tokenizer checksums. It stores the model and a persistent local Qdrant collection under `.local/`. Subsequent runs reuse the completed index. Run one command at a time because Qdrant local mode locks the index. Search and evaluation work offline without Docker, GPU or API keys.

Search prints the best passage from each of the first five distinct pages with its filename, physical page number and cosine similarity. Scores are similarities, not probabilities. Evaluation writes a new local report at `.local/dense-dev.json` by default, keeping the original benchmark separate.

### Baseline settings

1. Verify each PDF against the manifest. Extract sorted PyMuPDF text and collapse whitespace. Keep pages separate and skip pages without tokens.
2. Split pages into 256-token windows with 32 tokens of overlap, before adding special tokens. Keep the original passage, document ID, page number and starting token as payload. Only the passage tokens contribute to the document vector.
3. Run CPU inference in batches of 16. Normalize the 384-dimensional CLS vector. Prepend the [BGE retrieval instruction](https://huggingface.co/BAAI/bge-small-en-v1.5) only to queries.
4. Rank every chunk by exact cosine similarity in Qdrant and keep the highest-ranked chunk per page. Use no metadata filters, keyword scoring or reranker. Compute reciprocal rank over all distinct pages.

Latency includes query embedding, full ranking and page deduplication. It excludes model and index loading. A top-five page hit does not guarantee that the winning passage contains the answer. This experiment measures page retrieval only.

## Corpus

15 English-language annual reports or Form 10-K filings, totaling 1,587 PDF pages. Each company has one filing per fiscal year from 2022 through 2024.

| Company | ID prefix | Year end | PDF source |
| --- | --- | --- | --- |
| Apple | AAPL | September | AnnualReports |
| Amazon | AMZN | December | AnnualReports |
| Alphabet | GOOG | December | Alphabet investor relations via Q4 |
| Microsoft | MSFT | June | Stocklight |
| NVIDIA | NVDA | January | NVIDIA investor relations via Q4 |

The [manifest](data/manifest.json) pins source URLs, checksums, exact fiscal year ends and page counts. FY2024 refers to each company's own fiscal year. Comparisons span different dates and may use different segment definitions. Treat them as comparisons of reported figures.

## Reproduce the data

Tested with Python 3.14 on Windows. From the repo root in PowerShell, run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-data.txt
.\.venv\Scripts\python.exe scripts/dataset.py --fetch
```

On macOS or Linux use `.venv/bin/python` for the last two commands. Omit `--fetch` for an offline audit of existing files. No API keys are needed. The PDFs stay in `data/raw/` and are excluded from Git.

Downloads are spaced by host. If an archive rate-limits access, retry later. A changed PDF will fail verification because even the same filing with a new cover can shift every citation. Review the source and labels before adopting another version.

## Evaluation protocol

| Split | Questions | Use |
| --- | ---: | --- |
| [Development](eval/dev.jsonl) | 20 | Record the untuned baseline first, then inspect errors and tune |
| [Test](eval/test.jsonl) | 10 | Keep out of tuning. Compare frozen configurations at the end |
| [Abstention](eval/abstain.jsonl) | 5 | Check whether models decline unsupported requests |

The 30 answerable questions include 8 factual, 6 semantic, 5 keyword, 5 table and 6 cross-company comparisons. The five negative cases ask about plausible details that the reports do not establish. Their reasons are reviewer notes. The labels were prepared with AI assistance and have not had independent human review.

- Index only the manifest PDFs. Send only the question to retrieval. Keep reference answers, reasons, categories and evidence out of the index and prompts.
- A page is a pair of document ID and **one-based PDF page** counting from the cover. Printed numbers can differ. Each evidence group has a primary page and short whitespace-normalized quotes. Any listed alternative in that group is acceptable. A comparison needs both groups.
- For the first dense baseline, rank distinct document-page pairs by the best chunk rank. Record Hit@1, Hit@5, mean reciprocal rank of the first matching page, and the fraction with every required group in the top five. Report raw counts alongside rates. Score abstention separately.
- Labels target the named fiscal-year filings. Other years may repeat figures. Log unlisted valid pages for review before changing any labels, then version the benchmark and rerun all methods together.
- The audit checks hashes, page counts, question structure, coverage and exact quote presence. It cannot determine whether a quote logically supports an answer or prove a negative. Inspect the original table headers, units and reporting dates when adjudicating errors.

The splits share a corpus, so this measures performance on held-out questions about known documents. Ten test questions are too few to establish a reliable model ranking.
