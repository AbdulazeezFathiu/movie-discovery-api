from movies.models import Movie

from .keyword_search import keyword_search


def natural_language_search(query, limit=10):
    """
    Keyword search over movie titles and plots.

    Uses PostgreSQL full-text search (stemming, stop words,
    title words weighted above plot words) on an indexed column,
    instead of rebuilding a TF-IDF matrix on every request.
    """
    movies = keyword_search(
        query,
        limit=limit,
        movies=Movie.objects.exclude(overview=""),
    )

    return [
        {
            "id": movie.id,
            "title": movie.title,
            "overview": movie.overview,
            "similarity_score": round(float(movie.keyword_score), 4),
        }
        for movie in movies
    ]
