import json
import math
import statistics
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from movies.models import Movie
from movies.nlp.hybrid import hybrid_movie_search
from movies.nlp.search import natural_language_search
from movies.nlp.onnx_encoder import encode_query_onnx
from movies.nlp.semantic_search import embedded_movies, semantic_movie_search

EVAL_DIR = Path(settings.BASE_DIR) / "eval"
DEPTH = 10


def legacy_char_tfidf(query, limit):
    """
    Baseline: the keyword lane the hybrid search used before,
    a character n-gram TF-IDF fitted over the whole catalogue
    on every request. Kept here only for comparison.
    """
    from sklearn.feature_extraction.text import TfidfVectorizer

    movies = list(
        Movie.objects.exclude(overview="")
        .prefetch_related("genres")
        .order_by("id")
    )

    documents = [
        f"{m.title} {m.title} "
        f"{' '.join(g.name for g in m.genres.all())} {m.overview}"
        for m in movies
    ]

    vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        lowercase=True,
        sublinear_tf=True,
        max_features=10000,
    )

    matrix = vectorizer.fit_transform(documents)
    scores = (matrix @ vectorizer.transform([query]).T).toarray().ravel()

    ranked = sorted(
        range(len(movies)), key=lambda i: -scores[i]
    )[:limit]

    return [{"id": movies[i].id} for i in ranked if scores[i] > 0]


def legacy_python_vectors(query, limit):
    """
    Baseline: how semantic search worked before pgvector. Every
    request loaded all movie vectors into Python and scored them
    with NumPy. (The original also parsed them from JSON, which
    was slower still, so this flatters the old approach.)
    """
    import numpy as np

    rows = list(embedded_movies().values_list("movie_id", "vector"))
    matrix = np.asarray([vector for _, vector in rows], dtype=np.float32)
    scores = matrix @ encode_query_onnx(query)
    best = np.argsort(-scores)[:limit]

    return [{"id": rows[i][0]} for i in best]


METHODS = {
    "keyword (Postgres FTS)": lambda q, k: natural_language_search(q, k),
    "keyword (old char TF-IDF)": legacy_char_tfidf,
    "semantic (old: all vectors in Python)": legacy_python_vectors,
    "semantic (pgvector HNSW)": lambda q, k: semantic_movie_search(q, k),
    "hybrid, weighted sum": lambda q, k: hybrid_movie_search(
        q, k, method="weighted_sum"
    ),
    "hybrid, RRF": lambda q, k: hybrid_movie_search(q, k, method="rrf"),
}


def load_jsonl(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def percentile(values, pct):
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(pct / 100 * len(ordered)) - 1))
    return ordered[index]


class Command(BaseCommand):
    help = (
        "Measure search quality and latency on the known-item "
        "query set in eval/. Each query describes one movie "
        "without naming it; we record where that movie ranks."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--queries",
            type=Path,
            default=EVAL_DIR / "known_item_queries.jsonl",
        )
        parser.add_argument(
            "--methods",
            nargs="*",
            help="Subset of method names to run (substring match)",
        )
        parser.add_argument(
            "--output",
            type=Path,
            help="Also write the markdown report to this file",
        )

    def handle(self, *args, **options):
        queries = load_jsonl(options["queries"])

        ids = dict(
            Movie.objects.filter(
                tmdb_id__in=[q["tmdb_id"] for q in queries]
            ).values_list("tmdb_id", "id")
        )

        usable = [q for q in queries if q["tmdb_id"] in ids]

        if not usable:
            raise CommandError(
                "None of the target movies are loaded. Run "
                "load_tmdb_dataset and generate_embeddings first."
            )

        methods = METHODS

        if options["methods"]:
            methods = {
                name: fn for name, fn in METHODS.items()
                if any(s.lower() in name.lower() for s in options["methods"])
            }

        catalogue = Movie.objects.count()

        self.stdout.write(
            f"{len(usable)} of {len(queries)} queries have their "
            f"target loaded. Catalogue: {catalogue} movies.\n"
        )

        report = []
        self.ranks_by_method = {}

        for name, search in methods.items():
            # Warm up (model load, caches) before timing
            search(usable[0]["query"], DEPTH)

            ranks = []
            timings = []
            by_difficulty = {}

            for item in usable:
                started = time.perf_counter()
                results = search(item["query"], DEPTH)
                timings.append((time.perf_counter() - started) * 1000)

                result_ids = [r["id"] for r in results]
                target = ids[item["tmdb_id"]]

                rank = (
                    result_ids.index(target) + 1
                    if target in result_ids else None
                )

                ranks.append(rank)
                by_difficulty.setdefault(
                    item.get("difficulty", "all"), []
                ).append(rank)

            self.ranks_by_method[name] = ranks

            row = {
                "method": name,
                **self.metrics(ranks),
                "p50_ms": statistics.median(timings),
                "p95_ms": percentile(timings, 95),
                "by_difficulty": {
                    level: self.metrics(level_ranks)
                    for level, level_ranks in by_difficulty.items()
                },
            }

            report.append(row)

            self.stdout.write(
                f"  {name}: hit@1 {row['hit@1']:.1%}, "
                f"hit@10 {row['hit@10']:.1%}, MRR {row['mrr']:.3f}, "
                f"p50 {row['p50_ms']:.0f} ms"
            )

        markdown = self.markdown(report, len(usable), catalogue)
        markdown += self.paired("hybrid, weighted sum", "hybrid, RRF")

        self.stdout.write("\n" + markdown)

        if options["output"]:
            options["output"].write_text(markdown, encoding="utf-8")

    def paired(self, a, b):
        """
        Paired comparison of two methods on the same queries:
        how many queries each one finds (top 10) that the other
        misses, with an exact two-sided sign test on those.
        """
        if a not in self.ranks_by_method or b not in self.ranks_by_method:
            return ""

        hits_a = [bool(r) for r in self.ranks_by_method[a]]
        hits_b = [bool(r) for r in self.ranks_by_method[b]]

        only_a = sum(x and not y for x, y in zip(hits_a, hits_b))
        only_b = sum(y and not x for x, y in zip(hits_a, hits_b))

        n = only_a + only_b
        k = min(only_a, only_b)
        p_value = min(
            1.0,
            2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n,
        ) if n else 1.0

        return (
            f"\nPaired, top 10: {b} finds {only_b} targets that "
            f"{a} misses; {a} finds {only_a} that {b} misses "
            f"(two-sided sign test p = {p_value:.3f}).\n"
        )

    @staticmethod
    def metrics(ranks):
        total = len(ranks)

        def hit(k):
            return sum(1 for r in ranks if r and r <= k) / total

        return {
            "hit@1": hit(1),
            "hit@5": hit(5),
            "hit@10": hit(10),
            "mrr": sum(1 / r for r in ranks if r) / total,
            "ndcg@10": sum(
                1 / math.log2(r + 1) for r in ranks if r
            ) / total,
        }

    @staticmethod
    def markdown(report, query_count, catalogue):
        lines = [
            f"Known-item search, {query_count} queries, "
            f"{catalogue} movies, top {DEPTH} results.",
            "",
            "| Method | Hit@1 | Hit@5 | Hit@10 | MRR | nDCG@10 "
            "| p50 ms | p95 ms |",
            "|---|---|---|---|---|---|---|---|",
        ]

        for row in report:
            lines.append(
                f"| {row['method']} | {row['hit@1']:.1%} "
                f"| {row['hit@5']:.1%} | {row['hit@10']:.1%} "
                f"| {row['mrr']:.3f} | {row['ndcg@10']:.3f} "
                f"| {row['p50_ms']:.0f} | {row['p95_ms']:.0f} |"
            )

        levels = sorted(
            {level for row in report for level in row["by_difficulty"]}
        )

        lines += [
            "",
            "Hit@10 by query difficulty:",
            "",
            "| Method | " + " | ".join(levels) + " |",
            "|---|" + "---|" * len(levels),
        ]

        for row in report:
            lines.append(
                f"| {row['method']} | "
                + " | ".join(
                    f"{row['by_difficulty'][level]['hit@10']:.1%}"
                    for level in levels
                )
                + " |"
            )

        return "\n".join(lines) + "\n"
