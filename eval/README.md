# Search evaluation

How well does each search method find the movie a person is thinking of?

## The query set

`known_item_queries.jsonl` has 150 "known-item" queries: each one describes a
single film the way someone half-remembers it, without naming it.

```json
{"query": "heist inside people's dreams", "tmdb_id": 27205, "title": "Inception", "difficulty": "easy"}
```

- 150 well-known films across nine decades, including 16 not in English
- Difficulty: 50 easy (the central premise), 60 medium (a secondary detail or
  paraphrase), 40 hard (vague or mood-based)
- Written from general knowledge of the films, without reading the TMDB plot
  text they are searched against, so queries don't copy the indexed wording
- Checked for title words; the few left are ordinary ones like "day" or "man"
- Some hard queries mention directors or famous lines that no plot overview
  contains. They are deliberately unreachable by text search and keep the
  numbers honest.

## Metrics

Each query has exactly one correct movie, so we record its rank in the top 10:

- **Hit@k**: share of queries whose movie appears in the top k
- **MRR**: mean of 1/rank (0 when missed)
- **nDCG@10**: 1/log2(rank + 1), averaged
- **p50 / p95 ms**: request latency, including query encoding

`weighted sum` vs `RRF` also gets a paired sign test on the queries where
exactly one of them finds the movie.

## Running it

```bash
python manage.py load_tmdb_dataset path/to/tmdb5000.jsonl
python manage.py generate_embeddings
python manage.py evaluate_search --output eval/RESULTS.md
```

`RESULTS.md` holds the latest run (4,799 movies, Apple M-series laptop,
PostgreSQL 16 with pgvector 0.8, single-threaded ONNX Runtime).
