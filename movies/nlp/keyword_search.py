import re

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F

from movies.models import Movie

WORD = re.compile(r"[a-z0-9]+")

# ts_rank normalisation flags:
#   1  = divide by 1 + log(document length), so long plots
#        don't win just by containing more words
#   32 = rank / (rank + 1), which maps scores into 0..1
RANK_NORMALIZATION = 1 | 32


def build_search_query(text):
    """
    Turn free text into an OR query over its words, so a long
    natural-language query still matches documents containing
    only some of its terms. PostgreSQL stems the words and drops
    English stop words.

    Returns None when the text has no searchable words.
    """
    words = list(dict.fromkeys(WORD.findall(text.lower())))

    if not words:
        return None

    return SearchQuery(
        " | ".join(words),
        search_type="raw",
        config="english",
    )


def keyword_search(query, limit=10, movies=None):
    """
    Full-text search over title (weight A) and overview (weight B)
    using the GIN-indexed `search_document` column.

    Returns Movie objects annotated with `.keyword_score` (0..1),
    best first. `movies` optionally narrows the search to a
    Movie queryset.
    """
    if not isinstance(query, str):
        return []

    search_query = build_search_query(query)

    if search_query is None:
        return []

    movies = Movie.objects.all() if movies is None else movies

    return list(
        movies
        .filter(search_document=search_query)
        .annotate(
            keyword_score=SearchRank(
                F("search_document"),
                search_query,
                normalization=RANK_NORMALIZATION,
            )
        )
        .order_by("-keyword_score", "id")[:limit]
    )


def keyword_scores(query, movie_ids):
    """
    Keyword score for each of the given movies (0 if no match).
    """
    search_query = build_search_query(query) if query else None

    if search_query is None or not movie_ids:
        return {}

    rows = (
        Movie.objects
        .filter(id__in=movie_ids, search_document=search_query)
        .annotate(
            keyword_score=SearchRank(
                F("search_document"),
                search_query,
                normalization=RANK_NORMALIZATION,
            )
        )
        .values_list("id", "keyword_score")
    )

    return dict(rows)
