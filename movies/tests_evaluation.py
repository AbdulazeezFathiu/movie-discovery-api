import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from movies.management.commands.evaluate_search import Command
from movies.models import Movie


class EvaluationMetricTests(TestCase):

    def test_metrics(self):
        # Ranks 1, 3, missed, 10
        metrics = Command.metrics([1, 3, None, 10])

        self.assertEqual(metrics["hit@1"], 0.25)
        self.assertEqual(metrics["hit@5"], 0.5)
        self.assertEqual(metrics["hit@10"], 0.75)
        self.assertAlmostEqual(metrics["mrr"], (1 + 1 / 3 + 1 / 10) / 4)

    def test_command_reports_each_method(self):
        movie = Movie.objects.create(
            title="Target",
            overview="The one we want.",
            runtime=100,
            original_language="en",
            tmdb_id=42,
        )

        queries = tempfile.NamedTemporaryFile(
            "w", suffix=".jsonl", delete=False
        )
        queries.write(json.dumps({
            "query": "the one we want",
            "tmdb_id": 42,
            "difficulty": "easy",
        }) + "\n")
        queries.close()
        self.addCleanup(Path(queries.name).unlink)

        fake_methods = {
            "always right": lambda q, k: [{"id": movie.id}],
            "always wrong": lambda q, k: [],
        }

        out = StringIO()

        with patch(
            "movies.management.commands.evaluate_search.METHODS",
            fake_methods,
        ):
            call_command(
                "evaluate_search", queries=Path(queries.name), stdout=out
            )

        report = out.getvalue()
        self.assertIn("| always right | 100.0%", report)
        self.assertIn("| always wrong | 0.0%", report)
