[FinLens docs](README.md) / Evaluation

# Read and reproduce the results

Start with the [held-out report](../eval/results/phase-11.md) for the experiment or [download the JSON](../eval/results/phase-11.json) to inspect the five pages returned for each question. The measurements describe the Python pipeline. The browser edition uses a different index.

## What the results mean

**Retrieval.** The table counts questions for which the top five pages included every required filing. A cross-company comparison needs a matching page from each company.

| Structured passages | Development | Held-out test |
| --- | ---: | ---: |
| Hybrid search | 16/20 | 5/10 |
| Hybrid search with reranking | 14/20 | 8/10 |

The ordering changed between splits. The app kept its development default. Both generators saw the original hybrid passages, so the 8/10 result tells us only about page retrieval. See [the development comparison](../eval/results/phase-5.md) and [the held-out rankings](../eval/results/phase-11.md#where-the-rankings-changed).

**Answer verification.** Mistral and Llama 3 each attempted ten questions. The original verifier withheld all 20 drafts. With no displayed answers, average faithfulness and relevance for displayed answers are undefined. The separate [review of blocked drafts](../eval/results/phase-11.md#separate-review-of-blocked-drafts) scored only drafts that had passed the initial checks.

The [verifier replay](../eval/results/verifier-replay.json) reused the same questions, sources and generated text. The updated verifier accepted seven of those drafts. It also retained four of four positive controls and showed zero of ten responses on unsupported questions. The cases were already known when the verifier changed. Treat this as a regression check and reserve fresh questions for the next accuracy estimate.

## How to score one question

Suppose a question needs evidence from two companies. Of the first five pages, only the second matches the first company. No page matches the other company.

| Metric | Result | Reason |
| --- | ---: | --- |
| Hit@1 | 0 | The first page misses. |
| Hit@5 | 1 | At least one accepted page appears. |
| All@5 | 0 | One required company is missing. |
| Precision@5 | 20% | One of five pages matches. |
| Evidence recall@5 | 50% | One of two evidence groups is covered. |
| Reciprocal rank | 0.5 | The first accepted page ranks second. |

Mean reciprocal rank averages the last measure across questions. The excerpt check also asks whether the chosen passage contains the required text. A page can match while the selected passage misses a table row.

## Audit the published results

The audit uses Python 3.11 and the pinned Ragas package. It needs no PDFs, model credentials or running API. Run these PowerShell commands in the repository root.

```powershell
py -3.11 -m venv .local\metrics-env
.\.local\metrics-env\Scripts\python.exe -m pip install -r requirements-eval.txt
.\.local\metrics-env\Scripts\python.exe -m finlens.phase11_score --audit eval/results/phase-11.json
```

This recomputes page metrics from saved rankings, checks paired model inputs and verifies aggregate counts and score averages. It cannot recover private drafts or independently judge the claims again.

## Run your own experiment

1. Use the [local quickstart](quickstart.md) and stop the server before opening its index from another process.
2. Change one retrieval setting at a time. Compare the same [20 development questions](../eval/dev.jsonl) each time.
3. Inspect failures by question ID. Check whether the necessary page was missing, the chosen passage excluded the answer, the model declined or the verifier blocked a claim.

```powershell
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method hybrid evaluate
.\.venv\Scripts\python.exe -m finlens.baseline --pipeline structured --method rerank evaluate
.\.venv\Scripts\python.exe -m finlens.compare .local/structured-hybrid-dev.json .local/structured-rerank-dev.json
```

For full reproduction, follow the [frozen run instructions](../README.md#phase-11--held-out-evaluation). The [lock](../eval/phase-11-lock.json) records exact model digests and input fingerprints. A tag such as `latest` can point to different weights. Keep the published lock and results intact when running a new experiment.

## Evidence and limitations

The [test split](../eval/test.jsonl) contains ten answerable questions about the same filings used in development. The [five abstention cases](../eval/abstain.jsonl) measure handling of unsupported requests separately. The labels have not had independent human review. Unlisted valid pages, repeated disclosures and differences between fiscal years can affect the scores.

[Evaluation code](../finlens/phase11_score.py) · [Replay code](../finlens/replay_verifier.py) · [Source data](../data/manifest.json)
