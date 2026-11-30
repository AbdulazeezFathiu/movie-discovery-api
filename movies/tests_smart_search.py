from datetime import date
from unittest.mock import patch

import numpy as np
from django.test import TestCase

from movies.models import Genre, Movie, MovieEmbedding
from movies.nlp.semantic_search import MODEL_NAME
from movies.nlp.smart_search import smart_search


def unit_vector(index):
    vector = np.zeros(384, dtype=np.float32)
    vector[index] = 1.0
    return vector


class SmartSearchTests(TestCase):

    def setUp(self):
        scifi = Genre.objects.create(name="Science Fiction")
        drama = Genre.objects.create(name="Drama")

        def movie(title, year, runtime, genres, vector_index, rating=7.0):
            item = Movie.objects.create(
                title=title,
                overview=f"{title} plot with a twist ending.",
                release_date=date(year, 6, 1),
                runtime=runtime,
                original_language="en",
                rating=rating,
                vote_count=1000,
            )
            item.genres.set(genres)
            MovieEmbedding.objects.create(
                movie=item,
                vector=unit_vector(vector_index).tolist(),
                model_name=MODEL_NAME,
                source_updated_at=item.updated_at,
            )
            return item

        self.match = movie("Nineties Twist", 1995, 110, [scifi], 0)
        self.too_long = movie("Long Nineties", 1997, 150, [scifi], 0)
        self.wrong_decade = movie("Modern Twist", 2015, 100, [scifi], 0)
        self.wrong_genre = movie("Drama Twist", 1996, 100, [drama], 0)

    @patch("movies.nlp.hybrid.encode_query_onnx", return_value=unit_vector(0))
    def test_filters_are_applied(self, mock_encoder):
        parsed, results = smart_search(
            "90s sci-fi under 2 hours with a twist ending"
        )

        self.assertEqual([r["id"] for r in results], [self.match.id])
        # Only the theme is embedded, not the filter words
        mock_encoder.assert_called_once_with("twist ending")

    def test_filters_without_theme_rank_by_rating(self):
        parsed, results = smart_search("sci-fi")

        self.assertEqual(parsed.theme, "")
        self.assertEqual(len(results), 3)
        self.assertIn("weighted_rating", results[0])

    @patch("movies.nlp.hybrid.encode_query_onnx", return_value=unit_vector(0))
    def test_no_filters_falls_back_to_hybrid(self, mock_encoder):
        parsed, results = smart_search("a twist ending")

        self.assertFalse(parsed.has_filters)
        self.assertEqual(len(results), 4)

    @patch("movies.nlp.hybrid.encode_query_onnx", return_value=unit_vector(0))
    def test_endpoint_explains_interpretation(self, mock_encoder):
        response = self.client.get(
            "/api/movies/smart-search/",
            {"q": "90s sci-fi under 2 hours with a twist ending"},
            secure=True,
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(
            data["filters"],
            {
                "genres": ["Science Fiction"],
                "year_min": 1990,
                "year_max": 1999,
                "runtime_max": 120,
            },
        )
        self.assertEqual(data["theme"], "twist ending")
        self.assertEqual(data["results"][0]["title"], "Nineties Twist")

    def test_endpoint_requires_query(self):
        response = self.client.get("/api/movies/smart-search/", secure=True)
        self.assertEqual(response.status_code, 400)
