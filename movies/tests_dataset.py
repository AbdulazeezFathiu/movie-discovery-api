import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from movies.models import Genre, Movie


class LoadDatasetTests(TestCase):

    def write_dataset(self, rows):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".jsonl", delete=False
        )
        for row in rows:
            handle.write(json.dumps(row) + "\n")
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def row(self, tmdb_id, title, **extra):
        data = {
            "id": str(tmdb_id),
            "title": title,
            "overview": f"{title} overview.",
            "release_date": "1999-03-31",
            "runtime": "136.0",
            "original_language": "en",
            "vote_average": "7.9",
            "vote_count": "9000",
            "genres": json.dumps([
                {"id": 28, "name": "Action"},
                {"id": 878, "name": "Science Fiction"},
            ]),
            "cast": json.dumps([
                {"name": "Actor Two", "order": 1},
                {"name": "Actor One", "order": 0},
            ]),
            "crew": json.dumps([
                {"name": "Some Writer", "job": "Writer"},
                {"name": "The Director", "job": "Director"},
            ]),
        }
        data.update(extra)
        return data

    def test_loads_movies_with_relationships(self):
        path = self.write_dataset([
            self.row(603, "The Matrix"),
            self.row(604, "Empty", overview=""),
        ])

        call_command("load_tmdb_dataset", path, stdout=StringIO())

        movie = Movie.objects.get(tmdb_id=603)
        self.assertEqual(movie.runtime, 136)
        self.assertEqual(movie.rating, 7.9)
        self.assertEqual(movie.release_date.year, 1999)
        self.assertEqual(movie.director.name, "The Director")
        self.assertEqual(
            sorted(movie.genres.values_list("name", flat=True)),
            ["Action", "Science Fiction"],
        )
        self.assertEqual(movie.actors.count(), 2)

        # Movies without a plot are skipped
        self.assertFalse(Movie.objects.filter(tmdb_id=604).exists())

    def test_reloading_updates_instead_of_duplicating(self):
        path = self.write_dataset([self.row(603, "The Matrix")])
        call_command("load_tmdb_dataset", path, stdout=StringIO())

        path = self.write_dataset([
            self.row(603, "The Matrix", vote_average="8.1")
        ])
        call_command("load_tmdb_dataset", path, stdout=StringIO())

        self.assertEqual(Movie.objects.filter(tmdb_id=603).count(), 1)
        self.assertEqual(Movie.objects.get(tmdb_id=603).rating, 8.1)
        self.assertEqual(Genre.objects.count(), 2)
