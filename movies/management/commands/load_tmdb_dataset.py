import json
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from movies.models import Actor, Director, Genre, Movie

ACTORS_PER_MOVIE = 5


def parse_json_list(value):
    if not value or value == "None":
        return []

    if isinstance(value, list):
        return value

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return []


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def parse_number(value, cast, default):
    try:
        return cast(float(value))
    except (TypeError, ValueError):
        return default


class Command(BaseCommand):
    help = (
        "Load movies from the TMDB 5000 dataset (JSON lines with "
        "TMDB ids, genres, cast and crew). Gives a reproducible "
        "~4,800 movie catalogue for search benchmarks without a "
        "TMDB API key. Existing movies are matched on tmdb_id."
    )

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Only load the first N movies",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        path = options["path"]

        if not path.is_file():
            raise CommandError(f"File not found: {path}")

        rows = []

        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))

        rows = [
            row for row in rows
            if (row.get("overview") or "").strip()
            and row.get("overview") != "None"
        ]

        if options["limit"]:
            rows = rows[:options["limit"]]

        # Genres, actors and directors first, created in bulk
        genre_names = set()
        actor_names = set()
        director_names = set()

        for row in rows:
            row["_genres"] = [
                item["name"] for item in parse_json_list(row.get("genres"))
            ]
            row["_actors"] = [
                item["name"]
                for item in sorted(
                    parse_json_list(row.get("cast")),
                    key=lambda item: item.get("order", 0),
                )[:ACTORS_PER_MOVIE]
            ]
            row["_director"] = next(
                (
                    item["name"]
                    for item in parse_json_list(row.get("crew"))
                    if item.get("job") == "Director"
                ),
                None,
            )

            genre_names.update(row["_genres"])
            actor_names.update(row["_actors"])
            if row["_director"]:
                director_names.add(row["_director"])

        genres = self.ensure(Genre, genre_names)
        actors = self.ensure(Actor, actor_names)
        directors = self.ensure(Director, director_names)

        # Movies, upserted on tmdb_id
        movies = [
            Movie(
                tmdb_id=int(row["id"]),
                title=row["title"],
                overview=row["overview"].strip(),
                release_date=parse_date(row.get("release_date")),
                runtime=parse_number(row.get("runtime"), int, 0),
                original_language=row.get("original_language") or "",
                rating=parse_number(row.get("vote_average"), float, 0.0),
                vote_count=parse_number(row.get("vote_count"), int, 0),
                director=directors.get(row["_director"]),
            )
            for row in rows
        ]

        Movie.objects.bulk_create(
            movies,
            batch_size=500,
            update_conflicts=True,
            unique_fields=["tmdb_id"],
            update_fields=[
                "title",
                "overview",
                "release_date",
                "runtime",
                "original_language",
                "rating",
                "vote_count",
                "director",
                "updated_at",
            ],
        )

        movie_ids = dict(
            Movie.objects.filter(
                tmdb_id__in=[int(row["id"]) for row in rows]
            ).values_list("tmdb_id", "id")
        )

        # Relationships, replaced wholesale for loaded movies
        GenreLink = Movie.genres.through
        ActorLink = Movie.actors.through

        ids = list(movie_ids.values())
        GenreLink.objects.filter(movie_id__in=ids).delete()
        ActorLink.objects.filter(movie_id__in=ids).delete()

        GenreLink.objects.bulk_create(
            [
                GenreLink(
                    movie_id=movie_ids[int(row["id"])],
                    genre_id=genres[name].id,
                )
                for row in rows
                for name in dict.fromkeys(row["_genres"])
            ],
            batch_size=1000,
        )

        ActorLink.objects.bulk_create(
            [
                ActorLink(
                    movie_id=movie_ids[int(row["id"])],
                    actor_id=actors[name].id,
                )
                for row in rows
                for name in dict.fromkeys(row["_actors"])
            ],
            batch_size=1000,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded {len(rows)} movies, {len(genres)} genres, "
                f"{len(actors)} actors, {len(directors)} directors. "
                "Run generate_embeddings next."
            )
        )

    @staticmethod
    def ensure(model, names):
        """
        Return {name: instance}, creating any names that are missing.
        """
        existing = {
            item.name: item
            for item in model.objects.filter(name__in=names)
        }

        missing = [
            model(name=name) for name in names if name not in existing
        ]

        model.objects.bulk_create(missing, batch_size=1000)

        return {
            item.name: item
            for item in model.objects.filter(name__in=names)
        }
