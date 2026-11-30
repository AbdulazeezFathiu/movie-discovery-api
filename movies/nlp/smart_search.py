from django.db.models import Avg, ExpressionWrapper, F, FloatField, Max, Q

from movies.models import Movie
from movies.nlp.hybrid import DEFAULT_RANKING_METHOD, hybrid_movie_search
from movies.nlp.query_parser import parse_query

# Votes needed before a movie's rating is trusted fully
# (IMDb-style weighted rating, used when a query has no theme)
MIN_VOTES_FOR_RATING = 200


def reference_year():
    """
    Newest release year in the catalogue, so "recent" means
    recent relative to the data rather than to today.
    """
    latest = Movie.objects.aggregate(latest=Max("release_date"))["latest"]

    return latest.year if latest else 2017


def matching_movies(parsed):
    """
    Movies that satisfy every hard filter in the parsed query.
    A movie must have all requested genres.
    """
    movies = Movie.objects.all()

    for genre in parsed.genres:
        movies = movies.filter(genres__name=genre)

    if parsed.year_min is not None:
        movies = movies.filter(release_date__year__gte=parsed.year_min)

    if parsed.year_max is not None:
        movies = movies.filter(release_date__year__lte=parsed.year_max)

    if parsed.runtime_min is not None:
        movies = movies.filter(runtime__gte=parsed.runtime_min)

    if parsed.runtime_max is not None:
        movies = movies.filter(runtime__gt=0, runtime__lte=parsed.runtime_max)

    if parsed.language:
        movies = movies.filter(original_language=parsed.language)

    if parsed.rating_min is not None:
        movies = movies.filter(rating__gte=parsed.rating_min)

    return movies


def top_rated(movies, limit):
    """
    Rank by weighted rating, so a 9.0 from 3 votes doesn't beat
    an 8.3 from 10,000 votes.
    """
    mean = Movie.objects.aggregate(mean=Avg("rating"))["mean"] or 0
    m = MIN_VOTES_FOR_RATING

    weighted = ExpressionWrapper(
        (F("vote_count") * F("rating") + m * mean)
        / (F("vote_count") + m),
        output_field=FloatField(),
    )

    rows = (
        movies
        .annotate(weighted_rating=weighted)
        .order_by("-weighted_rating", "id")[:limit]
    )

    return [
        {
            "id": movie.id,
            "title": movie.title,
            "overview": movie.overview,
            "weighted_rating": round(movie.weighted_rating, 3),
        }
        for movie in rows
    ]


def smart_search(query, limit=10, method=DEFAULT_RANKING_METHOD):
    """
    Understand a request like "90s sci-fi under 2 hours with a
    twist ending":

    1. Parse it into hard filters (genre, years, runtime,
       language, rating) and a remaining theme ("twist ending").
    2. Apply the filters in the database.
    3. Rank the matching movies by hybrid search on the theme,
       or by weighted rating when there is no theme.

    Returns (parsed_query, results).
    """
    parsed = parse_query(query, reference_year=reference_year())

    if not parsed.has_filters:
        # Nothing to filter on: plain hybrid search on the text
        return parsed, hybrid_movie_search(query, limit, method=method)

    movies = matching_movies(parsed)

    if parsed.theme:
        results = hybrid_movie_search(
            parsed.theme,
            limit,
            method=method,
            movie_filter=Q(movie__in=movies),
        )
    else:
        results = top_rated(movies, limit)

    return parsed, results
