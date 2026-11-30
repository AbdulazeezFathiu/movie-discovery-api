import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from movies.models import Movie
from movies.nlp.hybrid import hybrid_movie_search
from movies.nlp.query_parser import parse_query
from movies.nlp.smart_search import reference_year, smart_search

EVAL_DIR = Path(settings.BASE_DIR) / "eval"
DEPTH = 10


def satisfies(movie, constraints, genre_names):
    """
    Does a movie meet every hand-labelled constraint?
    """
    year = movie.release_date.year if movie.release_date else None

    checks = {
        "genres": lambda v: set(v) <= genre_names,
        "year_min": lambda v: year is not None and year >= v,
        "year_max": lambda v: year is not None and year <= v,
        "runtime_min": lambda v: movie.runtime >= v,
        "runtime_max": lambda v: 0 < movie.runtime <= v,
        "language": lambda v: movie.original_language == v,
        "rating_min": lambda v: movie.rating >= v,
    }

    return all(checks[key](value) for key, value in constraints.items())


def same_constraints(parsed, gold):
    parsed = dict(parsed)
    gold = dict(gold)

    return (
        set(parsed.pop("genres", []) or []) == set(gold.pop("genres", []))
        and parsed == gold
    )


class Command(BaseCommand):
    help = (
        "Evaluate smart search on eval/filter_queries.jsonl: how "
        "often the parser reads the filters correctly, and what "
        "share of the top results actually meet the request, "
        "compared with plain hybrid search on the same text."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--queries",
            type=Path,
            default=EVAL_DIR / "filter_queries.jsonl",
        )
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        with options["queries"].open(encoding="utf-8") as handle:
            queries = [json.loads(line) for line in handle if line.strip()]

        year = reference_year()

        parsed_right = 0
        precision = {"hybrid": [], "smart": []}
        misses = []

        for item in queries:
            gold = item["constraints"]

            parsed = parse_query(item["query"], reference_year=year)

            if same_constraints(parsed.constraints(), gold):
                parsed_right += 1
            else:
                misses.append(
                    f"- `{item['query']}`: read as "
                    f"`{parsed.constraints()}`, labelled `{gold}`"
                )

            runs = {
                "hybrid": hybrid_movie_search(item["query"], DEPTH),
                "smart": smart_search(item["query"], DEPTH)[1],
            }

            for name, results in runs.items():
                movies = Movie.objects.prefetch_related("genres").in_bulk(
                    [r["id"] for r in results]
                )

                good = sum(
                    1
                    for r in results
                    if satisfies(
                        movies[r["id"]],
                        gold,
                        {g.name for g in movies[r["id"]].genres.all()},
                    )
                )

                # Missing results count as misses, so returning
                # fewer movies is never rewarded.
                precision[name].append(good / DEPTH)

        total = len(queries)

        def mean(values):
            return sum(values) / len(values)

        lines = [
            f"Filtered requests, {total} queries, "
            f"{Movie.objects.count()} movies.",
            "",
            f"Parser read the filters exactly right on "
            f"{parsed_right}/{total} queries ({parsed_right / total:.0%}).",
            "",
            f"| Method | Top-{DEPTH} results meeting every filter |",
            "|---|---|",
            f"| Hybrid search on the raw text | "
            f"{mean(precision['hybrid']):.1%} |",
            f"| Smart search | {mean(precision['smart']):.1%} |",
        ]

        if misses:
            lines += ["", "Parser disagreements:", ""] + misses

        report = "\n".join(lines) + "\n"

        self.stdout.write(report)

        if options["output"]:
            options["output"].write_text(report, encoding="utf-8")
