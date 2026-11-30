import unittest
from io import StringIO
from unittest.mock import patch

import numpy as np
from django.core.management import call_command
from django.test import TestCase

from movies.models import Movie, MovieEmbedding
from movies.nlp.onnx_encoder import MODEL_PATH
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


class GenerateEmbeddingsTests(CatalogueMixin, TestCase):

    def fake_encoder(self, texts, batch_size=32, session=None):
        return np.stack([unit_vector(1.0) for _ in texts])

    @patch("movies.management.commands.generate_embeddings.build_onnx_session")
    def test_embeds_new_and_changed_movies_only(self, mock_session):
        movie = self.make_movie("New", "Needs an embedding.")
        up_to_date = self.make_movie("Old", "Already embedded.", unit_vector(1.0))

        with patch(
            "movies.management.commands.generate_embeddings.encode_texts_onnx",
            side_effect=self.fake_encoder,
        ) as mock_encode:
            call_command("generate_embeddings", stdout=StringIO())

        texts = mock_encode.call_args[0][0]
        self.assertEqual(len(texts), 1)
        self.assertIn("Movie title: New.", texts[0])

        self.assertTrue(
            MovieEmbedding.objects.filter(movie=movie).exists()
        )
        self.assertEqual(MovieEmbedding.objects.count(), 2)
        self.assertIsNotNone(up_to_date)


@unittest.skipUnless(MODEL_PATH.is_file(), "ONNX model not downloaded")
class OnnxEncoderTests(TestCase):

    def test_batched_encoding_matches_single_encoding(self):
        from movies.nlp.onnx_encoder import encode_query_onnx, encode_texts_onnx

        texts = [
            "short",
            "a much longer piece of text so that padding is needed",
        ]

        batched = encode_texts_onnx(texts)
        single = np.stack([encode_query_onnx(text) for text in texts])

        np.testing.assert_allclose(batched, single, atol=1e-5)
        np.testing.assert_allclose(
            np.linalg.norm(batched, axis=1), 1.0, atol=1e-5
        )
