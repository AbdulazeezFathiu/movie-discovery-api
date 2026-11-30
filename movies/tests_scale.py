from unittest.mock import patch

import numpy as np
from django.test import TestCase

from movies.models import Movie, MovieEmbedding
from movies.nlp.hybrid import hybrid_movie_search
from movies.nlp.keyword_search import keyword_search
from movies.nlp.recommendation import recommend_similar_movies
from movies.nlp.semantic_search import MODEL_NAME


def unit_vector(*values):
    vector = np.zeros(384, dtype=np.float32)
    vector[:len(values)] = values
    return vector / np.linalg.norm(vector)


class CatalogueMixin:

    def make_movie(self, title, overview, vector=None):
        movie = Movie.objects.create(
            title=title,
            overview=overview,
            runtime=100,
            original_language="en",
        )

        if vector is not None:
            MovieEmbedding.objects.create(
                movie=movie,
                vector=vector.tolist(),
                model_name=MODEL_NAME,
                source_updated_at=movie.updated_at,
            )

        return movie


class KeywordSearchTests(CatalogueMixin, TestCase):

    def setUp(self):
        self.heist = self.make_movie(
            "The Heist", "A crew of thieves robs a casino vault."
        )
        self.space = self.make_movie(
            "Orbit", "Astronauts repair a failing space station."
        )

    def test_stemming_matches_word_forms(self):
        results = keyword_search("robbing vaults")
        self.assertEqual([m.id for m in results], [self.heist.id])

    def test_any_word_can_match(self):
        # A long natural query still matches on its useful words
        results = keyword_search("that movie where people rob a casino")
        self.assertEqual(results[0].id, self.heist.id)

    def test_title_words_outrank_plot_words(self):
        plot_only = self.make_movie(
            "Night Shift", "A heist goes wrong at a bank."
        )

        results = keyword_search("heist")

        self.assertEqual(
            [m.id for m in results], [self.heist.id, plot_only.id]
        )

    def test_no_searchable_words(self):
        self.assertEqual(keyword_search("!!! ???"), [])


class HybridRankingTests(CatalogueMixin, TestCase):

    def setUp(self):
        # Semantic favours "Orbit"; keywords favour "The Heist"
        self.heist = self.make_movie(
            "The Heist",
            "A crew plans a casino heist.",
            unit_vector(0.2, 1.0),
        )
        self.space = self.make_movie(
            "Orbit",
            "Astronauts drift in space.",
            unit_vector(1.0, 0.0),
        )

    @patch("movies.nlp.hybrid.encode_query_onnx")
    def test_rrf_rewards_appearing_in_both_lists(self, mock_encoder):
        mock_encoder.return_value = unit_vector(1.0, 0.1)

        results = hybrid_movie_search("casino heist", limit=2, method="rrf")

        # The heist is 2nd semantically but 1st (and only) on keywords
        self.assertEqual(results[0]["id"], self.heist.id)
        self.assertAlmostEqual(
            results[0]["hybrid_score"], round(1 / 62 + 1 / 61, 6)
        )

    @patch("movies.nlp.hybrid.encode_query_onnx")
    def test_both_scores_reported_for_every_candidate(self, mock_encoder):
        mock_encoder.return_value = unit_vector(1.0, 0.1)

        results = hybrid_movie_search("casino heist", limit=2)

        orbit = next(r for r in results if r["id"] == self.space.id)
        self.assertGreater(orbit["semantic_score"], 0.9)
        self.assertEqual(orbit["keyword_score"], 0.0)

    def test_unknown_method_rejected(self):
        with self.assertRaises(ValueError):
            hybrid_movie_search("space", method="magic")

    @patch("movies.views.hybrid_movie_search", return_value=[])
    def test_endpoint_accepts_rrf(self, mock_search):
        response = self.client.get(
            "/api/movies/hybrid-search/",
            {"q": "space", "ranking": "rrf"},
            secure=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ranking_method"], "rrf")
        self.assertEqual(response.json()["weights"], {"k": 60})

    def test_endpoint_rejects_unknown_ranking(self):
        response = self.client.get(
            "/api/movies/hybrid-search/",
            {"q": "space", "ranking": "magic"},
            secure=True,
        )

        self.assertEqual(response.status_code, 400)


class SimilarMoviesTests(CatalogueMixin, TestCase):

    def test_uses_embeddings_when_available(self):
        source = self.make_movie("A", "first", unit_vector(1.0, 0.0))
        close = self.make_movie("B", "second", unit_vector(0.9, 0.1))
        far = self.make_movie("C", "third", unit_vector(0.0, 1.0))

        results = recommend_similar_movies(source.id, limit=2)

        self.assertEqual([r["id"] for r in results], [close.id, far.id])
        self.assertGreater(
            results[0]["similarity_score"], results[1]["similarity_score"]
        )
