
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from movies.models import Movie
from .preprocessing import preprocess_text
from .semantic_search import embedded_movies
from .vector_index import nearest_movies


def recommend_similar_movies(movie_id, limit=5):
    """
    Movies similar to the given one.

    Uses the movie's embedding and the pgvector index when it has
    one; otherwise falls back to TF-IDF over plot descriptions.
    """
    record = embedded_movies().filter(movie_id=movie_id).first()

    if record is None:
        return tfidf_similar_movies(movie_id, limit)

    rows = nearest_movies(
        embedded_movies().exclude(movie_id=movie_id),
        record.vector,
        limit,
    )

    return [
        {
            "id": row.movie.id,
            "title": row.movie.title,
            "similarity_score": round(1 - float(row.distance), 4),
        }
        for row in rows
    ]


def tfidf_similar_movies(movie_id, limit=5):
    """
    Fallback for movies without an embedding yet. Builds TF-IDF
    vectors for the catalogue on the fly, so it is slower.
    """

    movies = list(
        Movie.objects.exclude(overview="")
        .order_by("id")
    )

    if len(movies) < 2:
        return []

    # Prepare movie descriptions
    descriptions = [
        preprocess_text(movie.overview)
        for movie in movies
    ]

    # Convert text to numerical vectors
    vectorizer = TfidfVectorizer()
    tfidf_matrix = vectorizer.fit_transform(descriptions)

    # Find the selected movie in the dataset
    movie_index = next(
        (index for index, movie in enumerate(movies)
         if movie.id == movie_id),
        None
    )

    if movie_index is None:
        return []

    # Compare selected movie against all others
    similarity_scores = cosine_similarity(
        tfidf_matrix[movie_index],
        tfidf_matrix
    ).flatten()

    recommendations = []

    for index, score in enumerate(similarity_scores):
        if index != movie_index:
            recommendations.append({
                "id": movies[index].id,
                "title": movies[index].title,
                "similarity_score": round(float(score), 4)
            })

    # Highest similarity first
    recommendations.sort(
        key=lambda item: item["similarity_score"],
        reverse=True
    )

    return recommendations[:limit]
