## Retrieval comparison (dev)

| Metric | dense_v1 | structured_v1 |
| --- | ---: | ---: |
| Pages | 1582 | 1582 |
| Chunks | 5476 | 11624 |
| hit_at_1 | 6/20 (30.0%) | 6/20 (30.0%) |
| hit_at_5 | 15/20 (75.0%) | 16/20 (80.0%) |
| all_at_5 | 13/20 (65.0%) | 15/20 (75.0%) |
| MRR | 0.4838 | 0.4869 |
| All reference excerpts in winning passages (top 5) | 12/20 | 11/20 |
| Median full ranking (ms) | 104.5 | 226.2 |

### Coverage by question type

| Category | Questions | Hit@5 before | Hit@5 after | All@5 before | All@5 after |
| --- | ---: | ---: | ---: | ---: | ---: |
| comparison | 4 | 3 | 2 | 1 | 1 |
| factual | 5 | 4 | 5 | 4 | 5 |
| keyword | 4 | 3 | 3 | 3 | 3 |
| semantic | 4 | 2 | 3 | 2 | 3 |
| table | 3 | 3 | 3 | 3 | 3 |

### First matching page rank and top-five coverage changes

Each rank counts distinct PDF pages. All@5 requires every evidence group.

| ID | Before | After | Hit@5 change | All@5 change |
| --- | ---: | ---: | --- | --- |
| FL-001 | 3 | 5 | unchanged | unchanged |
| FL-003 | 1 | 1 | unchanged | unchanged |
| FL-004 | 10 | 5 | gained | gained |
| FL-006 | 2 | 2 | unchanged | unchanged |
| FL-007 | 2 | 2 | unchanged | unchanged |
| FL-009 | 1 | 2 | unchanged | unchanged |
| FL-011 | 66 | 29 | unchanged | unchanged |
| FL-013 | 2 | 1 | unchanged | unchanged |
| FL-014 | 9 | 2 | gained | gained |
| FL-016 | 1 | 1 | unchanged | unchanged |
| FL-017 | 2 | 4 | unchanged | unchanged |
| FL-018 | 24 | 63 | unchanged | unchanged |
| FL-019 | 1 | 1 | unchanged | unchanged |
| FL-020 | 4 | 3 | unchanged | unchanged |
| FL-022 | 1 | 1 | unchanged | unchanged |
| FL-023 | 4 | 4 | unchanged | unchanged |
| FL-025 | 1 | 9 | lost | unchanged |
| FL-026 | 5 | 3 | unchanged | unchanged |
| FL-027 | 24 | 98 | unchanged | unchanged |
| FL-029 | 3 | 1 | unchanged | unchanged |
