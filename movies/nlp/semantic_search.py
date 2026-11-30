from movies.models import MovieEmbedding
from movies.nlp.onnx_encoder import encode_query_onnx
from movies.nlp.vector_index import nearest_movies


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSION = 384


def embedded_movies():
    """
    Embeddings produced by the current model.

    A movie edited since its embedding was made keeps its old
    vector until `generate_embeddings` runs again; a slightly
    stale vector is better than the movie vanishing from search.
    """
    return MovieEmbedding.objects.filter(model_name=MODEL_NAME)


def semantic_movie_search(query, limit=5, movie_filter=None):
    """
    Search movies by meaning.

    The query is embedded with ONNX Runtime, then PostgreSQL
    finds the closest movie vectors using the pgvector HNSW
    index (cosine distance). Nothing is loaded into Python
    except the final results.

    movie_filter: optional Q object on Movie fields
    (prefixed with movie__), used by smart search.
    """
    if not isinstance(query, str) or not query.strip():
        return []

    limit = max(1, int(limit))

    candidates = embedded_movies()

    if movie_filter is not None:
        candidates = candidates.filter(movie_filter)

    if not candidates.exists():
        return []

    query_vector = encode_query_onnx(query)

    rows = nearest_movies(candidates, query_vector, limit)

    return [
        {
            "id": row.movie.id,
            "title": row.movie.title,
            "overview": row.movie.overview,
            "similarity_score": round(1 - float(row.distance), 4),
        }
        for row in rows
    ]

