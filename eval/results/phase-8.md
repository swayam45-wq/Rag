# Phase 8 · Offline evaluation

**Keep structured hybrid search as the default.** It recovered 82.5% of the required evidence per question on average, compared with 77.5% after reranking. It found a qualifying page for every required filing on 16 of 20 questions. The [Phase 5 excerpt check](phase-5.md) found all the expected text in the selected passages on 14 of those 20 questions.

## Retrieval

Each row uses the same 20 development questions. Ragas 0.4.4 scored the five distinct PDF pages saved for each question in the earlier retrieval benchmarks. The [machine-readable results](phase-8.json) include all 160 question-level comparisons.

| Passages | Search | Page precision@5 | Evidence recall@5 |
| --- | --- | ---: | ---: |
| Fixed | Dense | 19% | 70% |
| Fixed | BM25 | 18% | 65% |
| Fixed | Hybrid | 21% | 75% |
| Fixed | Hybrid + reranker | 20% | 75% |
| Structured | Dense | 18% | 77.5% |
| Structured | BM25 | 18% | 62.5% |
| Structured | Hybrid | **22%** | **82.5%** |
| Structured | Hybrid + reranker | 19% | 77.5% |

- **Page precision** uses Ragas ID-based context precision. A page counts if its filing and physical PDF page match a primary or alternate label. A question with one accepted page can score at most 20% at five results. Other useful pages may be unlabeled.
- **Evidence recall** uses Ragas ID-based context recall. All acceptable pages for one required filing map to a single evidence group. Finding two alternatives from the same filing earns credit once. Finding one of two required filings earns 50% recall.
- Scores are averaged over questions. The evaluator checks the split and manifest hashes, question coverage, previous group ranks, Hit@5 and All@5. It rejects incomplete or inconsistent snapshots.

## Local model pilot

Both models received identical questions, instructions and structured hybrid passages. Only the question and passages entered the user prompt. We reused seven matching Mistral outputs from Phase 7 and generated seven Llama 3 outputs locally. Three timed-out Llama 3 requests succeeded on retry. The results exclude timing comparisons.

| Ollama model | Answered controls | Citation precision / recall | Reference figures present | Semantic similarity |
| --- | ---: | ---: | ---: | ---: |
| Llama 3 | 2/2 | 100% / 100% | 100% | 0.787 |
| Mistral | 2/2 | 100% / 100% | 75% | 0.694 |

**A correct citation can accompany an incomplete answer.** Both models cited page 5 of Apple's FY2022 filing for FL-001. Llama 3 included the 38% direct and 62% indirect shares. Mistral reported only the 38% share. Both included the two expected percentages for Amazon's Graviton comparison in FL-016.

Citation scores apply the same ID metrics to the distinct pages cited by verified answers. Figure coverage averages the fraction of distinct reference numbers present per answer, ignoring comma grouping. It cannot detect swapped labels or incorrect units. Ragas SemanticSimilarity compares the answers with references using the app's local BGE embeddings. Similar wording alone cannot establish factual accuracy. These metrics cover answered controls only.

| Unsupported questions | Abstained | Withheld by checks | Answer shown | Execution errors |
| --- | ---: | ---: | ---: | ---: |
| Llama 3 | 3 | 2 | 0 | 0 |
| Mistral | 2 | 3 | 0 | 0 |

An abstention includes a recognized statement of insufficient evidence. A withheld answer means the application's checks blocked the response. Neither model declined every unsupported question on its own.

This pilot is too small to rank models. The local model tags can change, and fresh generations may differ. No hosted GPT or Claude requests or LLM-based Ragas judging were used in this pilot. The ten held-out questions were reserved for [Phase 11](phase-11.md). See the [reproduction instructions](../../README.md#phase-8--offline-ragas-evaluation).
