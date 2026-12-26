[FinLens docs](README.md) / Architecture

# How FinLens finds and checks evidence

Both editions start from the same [filing manifest](../data/manifest.json). Each filing has a stable ID, a fiscal year, a PDF checksum and a page count. A reference such as `MSFT-2024#79` means the 79th physical page of that exact PDF. This lets retrieval, evaluation and the reader agree on a source.

## Local pipeline

```mermaid
flowchart TD
    PDF["15 verified PDFs"] --> Chunks["Page-bounded prose and tables"]
    Chunks --> Dense["BGE embeddings in Qdrant"]
    Chunks --> Lexical["SQLite FTS5 index"]
    Query["Question"] --> Dense
    Query --> Lexical
    Dense --> Fusion["Reciprocal rank fusion"]
    Lexical --> Fusion
    Fusion --> Pages["Best passage per distinct page"]
    Pages --> Scope["Selected filings and top five pages"]
    Pages -.-> Rerank["Optional CLI reranking of 50 pages"]
    Scope --> Search["Search results and PDF links"]
    Scope --> Generate["Local or explicitly enabled hosted model"]
    Generate --> Check["Validate claims against the cited PDF"]
    Check --> Answer["Cited answer or withheld result"]
    Generate --> Decline["Abstention"]
```

### 1. Ingest pages

[Dataset preparation](../scripts/dataset.py) verifies the PDF hashes and physical page counts. PyMuPDF extracts page text. The [structured chunker](../finlens/structured.py) identifies headings, prose and aligned numeric rows, then uses Unstructured’s section-aware chunking. It keeps each chunk inside one page, with a 256-token budget and a 32-token overlap for long prose. Tables split at row boundaries where possible.

The structured index has 11,624 chunks across 1,582 searchable pages. Five pages yielded no tokens. The difference matters when interpreting a missing result. There is no OCR stage, and a table can lose a heading or unit during extraction.

### 2. Combine two rankings

[Dense retrieval](../finlens/dense.py) uses a 384-dimensional BGE representation and exact cosine search in local Qdrant. It can match paraphrases. [BM25](../finlens/hybrid.py) uses SQLite FTS5 to find literal terms such as product codes.

Reciprocal rank fusion adds `1 / (60 + rank)` for each list in which a chunk appears. A chunk ranked second in dense search and third in BM25 receives `1/62 + 1/63`. A chunk missing from one list gets no contribution from that list. A higher fused score ranks earlier.

FinLens keeps the highest-ranked chunk on each distinct page. In the local app, a filing filter narrows the combined ranking before the first five pages are selected. A correct page can still contain a poorly chosen passage.

### 3. Experiment with reranking

The [MiniLM cross-encoder](../finlens/rerank.py) scores the question jointly with the best passage and metadata from each of the first 50 hybrid pages. It changes the order of those candidates. If the correct page originally ranked 135th, it cannot reach the top five through this step.

The web API uses structured hybrid search without this step. Complete filing coverage moved in opposite directions on development and test questions. See [the evaluation results](evaluation.md#what-the-results-mean) before changing the default.

To try reranking from the CLI, stop the local server first so it releases the collection lock.

```powershell
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method rerank index
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method rerank search "What does Alphabet say about TPUs in 2024?"
```

### 4. Generate and verify claims

[Answer generation](../finlens/ask.py) gives the model the question and numbered passages. Each generated claim must include its supporting passage ID. A comparison reuses the same evidence for both models. An empty claims list is an abstention.

The [current verifier](../finlens/verification.py) reuses the [original checks](../finlens/verification_v1.py) for citation validity, company and period coverage, scales, signs and PDF traceability. If a single unambiguous span covers the claim’s details, the verifier can narrow the evidence to one or two adjacent sentences. A local DeBERTa model checks whether the evidence supports the claim. Every claim must clear the 0.75 threshold for the answer to appear.

For example, a passage that says Windows revenue **grew** by $1.7 billion does not establish that Windows **exceeded Gaming** by $1.7 billion. The number matches, but the relationship differs. The [verification review](../eval/results/phase-11.md#verification-review) documents this failure.

## Browser edition

The [public demo](https://finlens-filings.vercel.app/) runs a smaller pipeline on the visitor’s device. A static index contains extracted filing text and quantized 64-dimensional vectors learned from page term frequencies using truncated singular value decomposition. A worker combines BM25 and latent similarity, then selects matching excerpts. The reader links each excerpt to its source PDF.

Browser results can differ from local rankings. The demo has no inference endpoint. After a visitor selects a model, a separate worker loads [WebLLM](https://webllm.mlc.ai/docs/user/basic_usage.html) and runs SmolLM2 or Qwen 2.5 on WebGPU. The build checks the runtime and license against pinned SHA-256 hashes. Model weights come from Hugging Face and WebAssembly from GitHub. Questions and excerpts stay in the browser.

Each request includes only the current question and up to five matching passages. The model selects a single source and drafts a short answer. FinLens rejects malformed responses, unknown source IDs and figures absent from the selected passage or its fiscal year. These checks cannot establish that a claim follows from the page. The model comparison and verification results in the evaluation screens come from recorded local experiments.

## What stays on disk

| Location | Contents | Tracked in Git |
| --- | --- | --- |
| `data/manifest.json` | Public filing URLs, metadata and checksums | Yes |
| `data/raw/` | Downloaded PDFs | No |
| `.local/` | Indexes, model files, cached responses, private judgments and generated static output | No |
| `eval/` | Labels, frozen settings and published results | Yes |
| `web/` | Shared interface, styles and [asset credits](../web/assets/NOTICE.txt) | Yes |

[Local setup](quickstart.md) · [API reference](api.md) · [Evaluation](evaluation.md)
