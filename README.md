# FinLens

Phase 1 provides a fixed set of public financial filings and questions for comparing retrieval methods and, later, GPT and Claude. No retrieval or model scores have been measured yet.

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
