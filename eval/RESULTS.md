Known-item search, 150 queries, 4799 movies, top 10 results.

| Method | Hit@1 | Hit@5 | Hit@10 | MRR | nDCG@10 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|
| keyword (Postgres FTS) | 21.3% | 38.7% | 46.7% | 0.293 | 0.334 | 6 | 8 |
| keyword (old char TF-IDF) | 24.0% | 42.0% | 50.7% | 0.322 | 0.366 | 1677 | 1724 |
| semantic (old: all vectors in Python) | 28.0% | 54.0% | 58.7% | 0.393 | 0.440 | 454 | 516 |
| semantic (pgvector HNSW) | 28.0% | 54.0% | 58.7% | 0.394 | 0.441 | 51 | 52 |
| hybrid, weighted sum | 32.0% | 54.0% | 59.3% | 0.420 | 0.463 | 77 | 82 |
| hybrid, RRF | 33.3% | 59.3% | 66.7% | 0.444 | 0.498 | 76 | 83 |

Hit@10 by query difficulty:

| Method | easy | hard | medium |
|---|---|---|---|
| keyword (Postgres FTS) | 64.0% | 20.0% | 50.0% |
| keyword (old char TF-IDF) | 66.0% | 25.0% | 55.0% |
| semantic (old: all vectors in Python) | 66.0% | 40.0% | 65.0% |
| semantic (pgvector HNSW) | 66.0% | 40.0% | 65.0% |
| hybrid, weighted sum | 68.0% | 40.0% | 65.0% |
| hybrid, RRF | 82.0% | 45.0% | 68.3% |

Paired, top 10: hybrid, RRF finds 18 targets that hybrid, weighted sum misses; hybrid, weighted sum finds 7 that hybrid, RRF misses (two-sided sign test p = 0.043).
