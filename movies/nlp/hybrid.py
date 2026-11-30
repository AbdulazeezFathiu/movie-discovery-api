from movies.models import Movie
from movies.nlp.onnx_encoder import encode_query_onnx
from movies.nlp.keyword_search import keyword_scores, keyword_search
from movies.nlp.semantic_search import embedded_movies
from movies.nlp.vector_index import nearest_movies


# Weighted-sum ranking
SEMANTIC_WEIGHT = 0.70
KEYWORD_WEIGHT = 0.30

# Reciprocal rank fusion constant (the standard value from
# Cormack et al., 2009). Larger k flattens the rank curve.
RRF_K = 60

# How many candidates each retriever contributes before fusion
CANDIDATES_PER_RETRIEVER = 50

RANKING_METHODS = ("weighted_sum", "rrf")
# RRF won the evaluation in eval/RESULTS.md (Hit@10 66.7% vs 59.3%)
DEFAULT_RANKING_METHOD = "rrf"


def hybrid_movie_search(
    query,
    limit=5,
    method=DEFAULT_RANKING_METHOD,
    movie_filter=None,
):
    """
    Hybrid search: meaning (pgvector) + keywords (PostgreSQL FTS).

    1. Each retriever returns its top candidates from the database.
    2. Both scores are computed for every candidate in the union.
    3. Candidates are ranked by either:
       - weighted_sum: 0.7 * semantic + 0.3 * keyword score
       - rrf: sum of 1 / (k + rank) over the two ranked lists,
         which needs no score calibration between retrievers

    movie_filter: optional Q object on Movie fields (prefixed with
    movie__), applied to both retrievers. Used by smart search.
    """
    if not isinstance(query, str) or not query.strip():
        return []

    if method not in RANKING_METHODS:
        raise ValueError(f"Unknown ranking method: {method}")

    limit = max(1, min(int(limit), 20))

    candidates = embedded_movies()

    if movie_filter is not None:
        candidates = candidates.filter(movie_filter)

    if not candidates.exists():
        return []

    query_vector = encode_query_onnx(query)

    # Step 1: candidates from each retriever, best first
    semantic_rows = nearest_movies(
        candidates, query_vector, CANDIDATES_PER_RETRIEVER
    )

    keyword_movies = keyword_search(
        query,
        limit=CANDIDATES_PER_RETRIEVER,
        movies=Movie.objects.filter(
            id__in=candidates.values("movie_id")
        ),
    )

    semantic_rank = {
        row.movie_id: rank
        for rank, row in enumerate(semantic_rows, start=1)
    }
    keyword_rank = {
        movie.id: rank
        for rank, movie in enumerate(keyword_movies, start=1)
    }

    # Step 2: both scores for every candidate
    candidate_ids = set(semantic_rank) | set(keyword_rank)

    semantic_score = {
        row.movie_id: 1 - float(row.distance)
        for row in nearest_movies(
            candidates.filter(movie_id__in=candidate_ids),
            query_vector,
            len(candidate_ids),
        )
    }
    keyword_score = {
        movie_id: float(score)
        for movie_id, score in keyword_scores(
            query, candidate_ids
        ).items()
    }

    movies = Movie.objects.in_bulk(candidate_ids)

    # Step 3: fuse
    results = []

    for movie_id in candidate_ids:
        semantic = semantic_score.get(movie_id, 0.0)
        keyword = keyword_score.get(movie_id, 0.0)

        if method == "rrf":
            score = sum(
                1 / (RRF_K + ranks[movie_id])
                for ranks in (semantic_rank, keyword_rank)
                if movie_id in ranks
            )
        else:
            score = (
                SEMANTIC_WEIGHT * min(max(semantic, 0.0), 1.0)
                + KEYWORD_WEIGHT * min(max(keyword, 0.0), 1.0)
            )

        movie = movies[movie_id]

        results.append({
            "id": movie.id,
            "title": movie.title,
            "overview": movie.overview,
            "semantic_score": round(semantic, 4),
            "keyword_score": round(keyword, 4),
            "hybrid_score": round(score, 6),
        })

    results.sort(
        key=lambda item: (-item["hybrid_score"], item["id"])
    )

    return results[:limit]
