# FinLens

FinLens compares retrieval methods over financial filings before introducing an answer model. Phase 2 measures dense retrieval on the fixed Phase 1 benchmark. The same evidence can later be used to compare GPT and Claude.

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
