import os
import time

from django.core.management.base import BaseCommand
from django.db.models import F

from movies.models import Movie, MovieEmbedding
from movies.nlp.onnx_encoder import (
    build_onnx_session,
    encode_texts_onnx,
)
from movies.nlp.semantic_search import MODEL_NAME


def movie_document(movie):
    """
    The text that represents a movie in embedding space.
    """
    genres = ", ".join(
        genre.name for genre in movie.genres.all()
    )

    return (
        f"Movie title: {movie.title}. "
        f"Genres: {genres}. "
        f"Plot: {movie.overview}"
    )


class Command(BaseCommand):
    help = (
        "Generate movie embeddings with the ONNX model "
        "(no PyTorch needed). Only new or changed movies are "
        "embedded unless --force is given."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Regenerate all existing embeddings",
        )

        parser.add_argument(
            "--batch-size",
            type=int,
            default=64,
            help="Movies encoded per model call",
        )

        parser.add_argument(
            "--threads",
            type=int,
            default=os.cpu_count() or 1,
            help="CPU threads for ONNX Runtime",
        )

    def handle(self, *args, **options):
        movies = (
            Movie.objects
            .exclude(overview="")
            .exclude(overview__isnull=True)
            .prefetch_related("genres")
            .order_by("id")
        )

        if not options["force"]:
            up_to_date = MovieEmbedding.objects.filter(
                model_name=MODEL_NAME,
                source_updated_at=F("movie__updated_at"),
            ).values("movie_id")

            movies = movies.exclude(id__in=up_to_date)

        movies = list(movies)

        if not movies:
            self.stdout.write("All embeddings are up to date.")
            return

        session = build_onnx_session(num_threads=options["threads"])
        batch_size = max(1, options["batch_size"])

        started = time.perf_counter()
        written = 0

        for start in range(0, len(movies), batch_size):
            batch = movies[start:start + batch_size]

            vectors = encode_texts_onnx(
                [movie_document(movie) for movie in batch],
                batch_size=batch_size,
                session=session,
            )

            MovieEmbedding.objects.bulk_create(
                [
                    MovieEmbedding(
                        movie=movie,
                        vector=vector.tolist(),
                        model_name=MODEL_NAME,
                        source_updated_at=movie.updated_at,
                    )
                    for movie, vector in zip(batch, vectors)
                ],
                update_conflicts=True,
                unique_fields=["movie"],
                update_fields=[
                    "vector",
                    "model_name",
                    "source_updated_at",
                    "updated_at",
                ],
            )

            written += len(batch)
            self.stdout.write(f"  {written}/{len(movies)} embedded")

        elapsed = time.perf_counter() - started

        self.stdout.write(
            self.style.SUCCESS(
                f"Embedded {written} movies in {elapsed:.1f}s"
            )
        )
