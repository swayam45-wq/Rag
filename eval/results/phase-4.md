# Phase 4 retrieval benchmark

On 20 development questions, both hybrid runs found a labeled page in the top five for 17 questions. Structured hybrid covered all required filings for 16 questions and returned all labeled excerpts for 14. Fixed-window hybrid ranked a correct page first more often and took less than half the time.

## Results

Each count is out of 20 except the comparison column, which counts questions with both required filings in the top five out of four. MRR uses the first matching page anywhere in the ranking. Timings are medians from six sequential runs on one CPU machine, including query embedding where applicable and excluding index loading and evidence checks.

| Passages | Method | Hit@1 | Hit@5 | All@5 | All excerpts@5 | Comparisons | MRR | Median ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed | Dense | 6 | 15 | 13 | 12 | 1 | 0.4838 | 102.1 |
| Fixed | [BM25](fixed-bm25-v1-dev.json) | 8 | 14 | 12 | 11 | 1 | 0.5466 | 33.4 |
| Fixed | [Hybrid](fixed-hybrid-v1-dev.json) | **9** | **17** | 13 | 13 | 0 | **0.6288** | 155.1 |
| Structured | Dense | 6 | 16 | 15 | 11 | 1 | 0.4869 | 221.7 |
| Structured | [BM25](structured-bm25-v1-dev.json) | 6 | 14 | 11 | 10 | 0 | 0.4579 | 45.9 |
| Structured | [Hybrid](structured-hybrid-v1-dev.json) | 7 | **17** | **16** | **14** | 1 | 0.5454 | 343.6 |

Hit@5 needs one accepted page. All@5 needs a page for every required filing. The excerpt check requires each filing's selected passage to contain all reference snippets for one accepted page after whitespace normalization. Neither measure establishes generated answer quality.

The dense controls reproduced the original [fixed](dense-v1-dev.json) and [structured](structured-v1-dev.json) rankings. Timings here use fresh runs alongside BM25 and hybrid. A second evaluation reproduced the four new top-five lists and evidence-group ranks for all questions.

## What changed

- On FL-011, the structured Google Cloud passage ranked 32nd by cosine and 8th by BM25 among chunks. Combined, it ranked first. The target page had ranked 29th with structured dense retrieval.
- On FL-018, structured hybrid moved the labeled TPU page from 63rd to fourth.
- On FL-014, structured hybrid moved the labeled page from second to sixth. It lost a hit despite the overall improvement.
- Fixed hybrid returned one required filing for every comparison but never both. For FL-029, the missing Amazon page was seventh.

### Comparison failures

These are **distinct page ranks** for the first accepted page from each filing. A reranker restricted to the first 50 pages cannot recover a page outside that set. A 50-chunk pool may cover even fewer pages.

| ID | Required filings in order | Fixed hybrid | Structured hybrid |
| --- | --- | --- | --- |
| FL-025 | Apple, Microsoft | 1, 83 | 21, 290 |
| FL-026 | Amazon, Alphabet | 28, 1 | 12, 1 |
| FL-027 | Microsoft, NVIDIA | 2, 48 | 9, 64 |
| FL-029 | Amazon, Alphabet | 7, 1 | 4, 1 |

Before evaluating a reranker, measure how often all required filings are present in its actual candidate pool. For multi-company questions, consider a separate experiment retrieving candidates for each named company.

### Sensitivity to missing labels

The primary results use the original labels. If the two additional pages from [Phase 2 label review](../../README.md#label-review) also count, fixed hybrid Hit@5 moves from 17/20 to 19/20 and structured hybrid stays at 17/20. This is a sensitivity check only. No labels were edited. The ten held-out questions and five abstention cases were excluded.
