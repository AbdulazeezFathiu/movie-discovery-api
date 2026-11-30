import numpy as np

from movies.models import (
    Review,
    Watchlist,
    WatchedMovie,
)

from .semantic_search import EMBEDDING_DIMENSION, embedded_movies
from .vector_index import nearest_movies


def user_preferences(user):
    """
    Movie id -> weight for movies the user has shown they like:
    reviews rated 7+ (weight rating/10) and watchlisted movies
    (weight at least 0.7).
    """
    weights = {}

    liked_reviews = Review.objects.filter(
        user=user,
        rating__gte=7,
    ).values_list("movie_id", "rating")

    for movie_id, rating in liked_reviews:
        weights[movie_id] = rating / 10

    watchlisted_ids = Watchlist.objects.filter(
        user=user
    ).values_list("movie_id", flat=True)

    for movie_id in watchlisted_ids:
        weights[movie_id] = max(weights.get(movie_id, 0), 0.7)

    return weights


def known_movie_ids(user):
    """
    Movies the user has rated, watched or watchlisted.
    These are never recommended back to them.
    """
    rated = Review.objects.filter(user=user).values_list(
        "movie_id", flat=True
    )
    watched = WatchedMovie.objects.filter(user=user).values_list(
        "movie_id", flat=True
    )
    watchlisted = Watchlist.objects.filter(user=user).values_list(
        "movie_id", flat=True
    )

    return set(rated) | set(watched) | set(watchlisted)


def personalized_recommendations(user, limit=5):
    """
    Content-based recommendations.

    1. Build a taste vector: the weighted average of the
       embeddings of movies the user liked.
    2. Ask PostgreSQL (pgvector) for the movies closest to that
       vector, excluding anything the user already knows.

    Only the user's liked embeddings are read into Python;
    the catalogue-wide search happens in the database.
    """
    preferences = user_preferences(user)

    if not preferences:
        return []

    liked = embedded_movies().filter(movie_id__in=preferences)

    vectors = []
    weights = []

    for record in liked:
        vector = np.asarray(record.vector, dtype=np.float32)

        if vector.shape != (EMBEDDING_DIMENSION,):
            continue

        vectors.append(vector * preferences[record.movie_id])
        weights.append(preferences[record.movie_id])

    if not vectors:
        return []

    taste = np.sum(vectors, axis=0) / sum(weights)

    norm = np.linalg.norm(taste)

    if not np.isfinite(norm) or norm == 0:
        return []

    taste = taste / norm

    candidates = embedded_movies().exclude(
        movie_id__in=known_movie_ids(user)
    )

    rows = nearest_movies(candidates, taste, limit)

    return [
        {
            "id": row.movie.id,
            "title": row.movie.title,
            "overview": row.movie.overview,
            "similarity_score": round(1 - float(row.distance), 4),
        }
        for row in rows
    ]
