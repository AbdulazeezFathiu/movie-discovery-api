from functools import lru_cache

from django.db import connection, transaction
from pgvector.django import CosineDistance


@lru_cache(maxsize=1)
def supports_iterative_scan():
    """
    pgvector 0.8+ can keep scanning the HNSW index until enough
    rows pass a filter. Older versions return at most ef_search
    candidates, so a strict filter could return too few results.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT extversion FROM pg_extension "
            "WHERE extname = 'vector'"
        )
        row = cursor.fetchone()

    if not row:
        return False

    major, minor = (int(part) for part in row[0].split(".")[:2])

    return (major, minor) >= (0, 8)


def nearest_movies(queryset, vector, limit):
    """
    Return the `limit` MovieEmbedding rows closest to `vector`
    by cosine distance, each annotated with `.distance`.

    Runs as one SQL query ordered by the pgvector distance
    operator, so PostgreSQL can answer it from the HNSW index.
    """
    rows = (
        queryset
        .select_related("movie")
        .annotate(distance=CosineDistance("vector", vector))
        .order_by("distance")[:limit]
    )

    with transaction.atomic():
        with connection.cursor() as cursor:
            # The index returns ef_search candidates per scan;
            # make sure that is at least the number we need.
            cursor.execute(
                "SET LOCAL hnsw.ef_search = %s",
                [max(40, int(limit) * 2)],
            )

            if supports_iterative_scan():
                cursor.execute(
                    "SET LOCAL hnsw.iterative_scan = strict_order"
                )

        return list(rows)
