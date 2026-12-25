# Phase 5 · Does reranking improve the evidence?

**Keep structured hybrid as the default for cited answers.** On the 20 development questions, MiniLM placed the right page first more often for structured passages, but it returned all required pages less often and took longer. The cross-encoder remains an optional experiment.

## Paired results

| Passages | Method | Hit@1 | Hit@5 | All@5 | All excerpts@5 | MRR | Median ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed | [Hybrid](fixed-hybrid-v1-dev.json) | 9/20 | 17/20 | 13/20 | 13/20 | 0.6288 | 155 |
| Fixed | [Reranked](fixed-rerank-v1-dev.json) | 8/20 | 16/20 | 14/20 | 14/20 | 0.5820 | 1,851 |
| Structured | [Hybrid](structured-hybrid-v1-dev.json) | 7/20 | 17/20 | 16/20 | 14/20 | 0.5454 | 344 |
| Structured | [Reranked](structured-rerank-v1-dev.json) | 9/20 | 17/20 | 14/20 | 13/20 | 0.6180 | 1,865 |

Hit@5 counts one accepted page. All@5 requires an accepted page for every required filing. The excerpt diagnostic requires the chosen passage on one accepted page per filing to contain all of that page's reference snippets after whitespace normalization. This stricter measure can miss paraphrases or split quotations.

Latency includes local query encoding, both retrieval methods, fusion, deduplication and any reranking. Index loading and the subsequent evidence audit are excluded. Hybrid timings come from Phase 4 on the same machine. They are indicative, not a controlled speed test. The median reranking stage alone took 1,693 ms for fixed windows and 1,532 ms for structured passages.

## Candidate coverage

Only the best hybrid chunk on each of the first 50 distinct pages is eligible. Every row below counts questions out of 20.

| Candidate pool | Any required page | All required pages | All excerpts in eligible passages |
| --- | ---: | ---: | ---: |
| Fixed | 19 | 18 | 17 |
| Structured | 20 | 18 | 15 |

The candidate pool sets an upper bound. For example, a structured reranker that always picked the best available passages still could not exceed 15/20 on the strict excerpt check. Improving passage selection within a page may help before trying another model.

## Where comparisons failed

Both filings appeared in the final five on 1/4 fixed-window comparisons and 0/4 structured comparisons. The table shows the first accepted page rank for each filing in order, before and after structured reranking.

| Question | Filings | Hybrid | Reranked | Diagnosis |
| --- | --- | --- | --- | --- |
| FL-025 | Apple, Microsoft | 21, 290 | 5, 290 | Microsoft was outside the pool. |
| FL-026 | Amazon, Alphabet | 12, 1 | 12, 1 | Both were available. Amazon stayed below the cutoff. |
| FL-027 | Microsoft, NVIDIA | 9, 64 | 38, 64 | NVIDIA was outside the pool. |
| FL-029 | Amazon, Alphabet | 4, 1 | 6, 2 | Reranking displaced Amazon. |

The fixed-window model rescued FL-029 by moving Amazon from seventh to fifth. On FL-011, the fixed-window target remained 67th and could never reach the reranker. A future experiment could retrieve candidates for each named company before merging them.

In a separate CLI check, “What does Alphabet say about TPUs in 2024?” promoted an unrelated internal-control passage on Alphabet's 2024 PDF page 52 from 23rd to first. Matching the company and year is insufficient evidence of relevance. This example is outside the scored question set.

## Protocol and limitations

- Frozen Phase 1 development labels and Phase 4 hybrid inputs. The held-out test and abstention splits were excluded.
- The local [MiniLM cross-encoder](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/tree/233902d25c440f23af6f7d6e94d2946bac0bee0a) scores a question paired with company, fiscal year, optional heading and passage. This tests the combined effect of the cross-encoder and source context.
- Raw logits order the first 50 pages, with ties preserving hybrid order. The unscored tail keeps its original positions for full-list MRR. No calibration, tuning or score blending was applied.
- With the [two additional pages identified in Phase 2](../../README.md#label-review), structured reranked Hit@5 would reach 18/20 and fixed reranked Hit@5 would remain 16/20. This sensitivity check does not change the reported benchmark.
- One question moves the rate by five percentage points. These results describe the development set and do not establish answer quality or generalization.
