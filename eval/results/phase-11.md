# Phase 11 · Held-out evaluation

**Neither model produced an answer the app would display.** All 20 attempts completed. FinLens blocked every draft, including four that matched the reference facts and cited supporting passages. Answer coverage is the main barrier to using the app for research.

**Reranking recovered three missing filings.** Structured hybrid search found a labeled page for every required filing on 5 of 10 questions. Adding the reranker raised that to 8 of 10. Both methods missed complete evidence for both cross-company comparisons.

On the [development questions](phase-8.md), structured hybrid led 16/20 to 14/20 on the same measure. The ten test questions provide too little evidence to change the default or claim a general winner. Both local models saw the five passages from the original structured hybrid ranking. The reranked results measure retrieval alone.

## Retrieval

Each count is out of ten. A hit requires at least one accepted page. “All filings” requires an accepted page for every evidence group. “All excerpts” also requires that the selected passages contain the reference wording after whitespace normalization.

| Passages | Search | Hit@1 | Hit@5 | All filings@5 | All excerpts@5 | Precision@5 | Recall@5 | MRR |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed | Dense | 2 | 5 | 4 | 2 | 12% | 45% | 0.329 |
| Fixed | BM25 | 1 | 7 | 6 | 5 | 20% | 65% | 0.319 |
| Fixed | Hybrid | 2 | 8 | 6 | 4 | **24%** | 70% | 0.447 |
| Fixed | Hybrid + reranker | 3 | 8 | 7 | 4 | 18% | 75% | 0.486 |
| Structured | Dense | 3 | 6 | 5 | 4 | 14% | 55% | 0.424 |
| Structured | BM25 | 5 | 6 | 5 | 5 | 16% | 55% | 0.564 |
| Structured | Hybrid (app) | 3 | 6 | 5 | 4 | 14% | 55% | 0.430 |
| Structured | Hybrid + reranker | **6** | **8** | **8** | **7** | 18% | **80%** | **0.702** |

Ragas 0.4.4 scored page IDs and evidence groups. Precision is the fraction of five distinct pages that match the labels. Two matching pages from one filing can raise precision. Recall gives credit once per required filing and averages across questions. A single filing out of two earns 50%. Mean reciprocal rank (MRR) uses the first labeled page in the full ranking.

### Where the rankings changed

| Question | Evidence | Hybrid rank | After reranking |
| --- | --- | ---: | ---: |
| FL-005 | NVIDIA workforce, FY2022 p. 11 | 27 | 1 |
| FL-010 | Amazon AWS sales drivers, FY2024 p. 37 | 18 | 2 |
| FL-024 | Microsoft Windows and Gaming revenue, FY2024 p. 96 | 10 | 1 |
| FL-028 | Apple and Alphabet net income, FY2024 | 3 and 17 | 10 and 29 |
| FL-030 | NVIDIA and Amazon net income, FY2022 | 13 and 135 | 12 and 135 |

FL-012 illustrates why page hits need a second check. Both methods ranked NVIDIA’s FY2023 page 38 first. Neither winning passage included all the reference text. An exact excerpt check can also miss a valid paraphrase.

## What reached the reader

| Outcome on ten answerable questions | Llama 3 | Mistral |
| --- | ---: | ---: |
| Shown | 0 | 0 |
| Model declined | 0 | 0 |
| Blocked by initial format, citation or figure checks | 3 | 5 |
| Blocked for missing a requested company | 1 | 1 |
| Blocked by the entailment threshold | 6 | 4 |
| Execution errors | 0 | 0 |

Both models attempted every question. Each received the same five passages in the same order. Half the drafts failed an entailment check, which asks whether the cited passage supports the claim. Failure at that stage can reflect a verifier error, an unsupported claim or both. With no accepted answers, faithfulness and relevance for displayed answers are undefined. The pilot’s two positive controls per model are excluded.

## Separate review of blocked drafts

After observing the rejections, we used Ragas to review every blocked draft that passed the initial checks. These scores describe a selected subset of drafts. They cannot change which answers the app displays.

| Model | Drafts scored | Mean faithfulness | Mean answer relevance |
| --- | ---: | ---: | ---: |
| Llama 3 | 7/10 | 0.571 | 0.767 |
| Mistral | 5/10 | 0.800 | 0.879 |

The two subsets differ, so the averages cannot rank the models. The judge found support for all statements in eight drafts across four questions. Even a fully supported draft can omit a requested fact. For example, Llama 3 named the topics in FL-015 but omitted the requested article number. The judge could use all five passages while the app checks each claim against its own citation.

The full offline replay matched the saved report byte for byte. To repeat only the reader-facing evaluation after exporting the local generations, run `finlens.phase11_score` with `--answers-only --offline` in the metrics environment.

## Verification review

- **FL-002.** Apple’s FY2023 filing states that the year spanned 53 weeks and the extra week fell in the first quarter. Both drafts gave these facts. The verifier stopped at scores of 0.555 and 0.577, below its fixed 0.75 threshold. See PDF pages 23 and 36.
- **FL-008.** Microsoft’s FY2024 filing, page 79, explicitly gives October 13, 2023 and $75.4 billion for the Activision Blizzard acquisition. Both models cited that passage and gave the date and price. The verifier rejected them with scores below 0.02.
- **FL-021.** Both models received the Amazon subscription revenue row from FY2024 page 79. Mistral assigned the 2022 figure to 2023. Llama 3 gave the correct totals and computed the $4,165 million increase, but cited FY2023 page 81, which lacks the 2024 value. The first check blocked both drafts. Even with the right citation, the increase requires subtraction and does not appear verbatim in the row.
- **FL-024.** Llama 3’s draft scored 0.935 for relevance and 0 for faithfulness. Microsoft’s FY2024 page 47 reports $1.7 billion in year-over-year Windows revenue growth. The draft treated that number as the gap between Windows and Gaming. The correct table on page 96 appeared at rank 10 before reranking and rank 1 afterwards. The verifier blocked the unsupported comparison.

These examples show why a lower threshold alone is risky. The next development experiment should isolate the supporting sentence or table row, retain column headers and units, and check calculations separately. Use new development examples and fresh held-out questions for any follow-up claim. The original threshold, prompts and labels stayed fixed.

## Protocol and limits

The [lock](../phase-11-lock.json) records the split and corpus hashes, eight development configuration hashes, prompt fingerprint, model digests and verifier settings. The ten answerable questions share the original 15 filings with development. No reference answer, evidence label or question category entered retrieval or generation. The five unsupported controls remain in the [separate pilot](phase-8.md).

The local runs used Ollama with temperature zero and the same evidence for each pair. The exporter checks ordered page IDs and input hashes and repeats the application’s PDF and claim checks. It stops on execution failures. Only accepted answers qualify for citation precision and recall, reference figure coverage and BGE semantic similarity. Missing scores stay null.

Ragas Faithfulness uses local Qwen3 8B to decompose the response and judge its statements against all five retrieved passages. AnswerRelevancy uses one reverse question per response and the app’s BGE embeddings. The single reverse question makes this estimate sensitive to the judge’s phrasing. Neither metric establishes that an answer includes every requested fact or cites the right page. These labels and judgments have not had independent human review.

See the [question-level JSON](phase-11.json) and [reproduction steps](../../README.md#phase-11--held-out-evaluation).
