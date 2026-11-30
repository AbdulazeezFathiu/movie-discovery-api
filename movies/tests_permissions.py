from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Genre, Movie

User = get_user_model()


class MovieWritePermissionTests(APITestCase):
    """
    The movie catalogue is public to read, but only
    staff users may create, update or delete movies.
    """

    def setUp(self):
        self.genre = Genre.objects.create(name="Drama")

        self.movie = Movie.objects.create(
            title="Original Title",
            overview="A quiet drama.",
            runtime=100,
            original_language="en",
        )
        self.movie.genres.add(self.genre)

        self.user = User.objects.create_user(
            username="viewer",
            password="StrongPassword123!",
        )

        self.admin = User.objects.create_user(
            username="admin",
            password="StrongPassword123!",
            is_staff=True,
        )

        self.list_url = "/api/movies/"
        self.detail_url = f"/api/movies/{self.movie.id}/"

        self.payload = {
            "title": "New Movie",
            "overview": "Something new.",
            "runtime": 90,
            "original_language": "en",
            "genres": [self.genre.id],
        }

    # Reads stay public

    def test_anyone_can_list_movies(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_anyone_can_read_a_movie(self):
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    # Anonymous users cannot write

    def test_anonymous_cannot_create_movie(self):
        response = self.client.post(
            self.list_url, self.payload, format="json"
        )
        self.assertEqual(
            response.status_code, status.HTTP_401_UNAUTHORIZED
        )
        self.assertEqual(Movie.objects.count(), 1)

    def test_anonymous_cannot_update_movie(self):
        response = self.client.patch(
            self.detail_url, {"title": "Hacked"}, format="json"
        )
        self.assertEqual(
            response.status_code, status.HTTP_401_UNAUTHORIZED
        )
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Original Title")

    def test_anonymous_cannot_delete_movie(self):
        response = self.client.delete(self.detail_url)
        self.assertEqual(
            response.status_code, status.HTTP_401_UNAUTHORIZED
        )
        self.assertTrue(Movie.objects.filter(id=self.movie.id).exists())

    # Logged-in non-staff users cannot write

    def test_regular_user_cannot_create_movie(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.list_url, self.payload, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_regular_user_cannot_delete_movie(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Movie.objects.filter(id=self.movie.id).exists())

    # Staff users can write

    def test_admin_can_create_movie(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            self.list_url, self.payload, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_admin_can_update_movie(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            self.detail_url, {"title": "Updated"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Updated")

    def test_admin_can_delete_movie(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(Movie.objects.filter(id=self.movie.id).exists())


class MovieReadOnlyFieldTests(APITestCase):
    """
    TMDB-sourced fields cannot be changed through the API,
    even by staff users.
    """

    def setUp(self):
        self.genre = Genre.objects.create(name="Drama")

        self.movie = Movie.objects.create(
            title="Imported Movie",
            overview="From TMDB.",
            runtime=100,
            original_language="en",
            tmdb_id=1234,
            rating=7.5,
            vote_count=900,
        )

        self.admin = User.objects.create_user(
            username="admin",
            password="StrongPassword123!",
            is_staff=True,
        )

        self.client.force_authenticate(user=self.admin)

    def test_tmdb_fields_ignored_on_update(self):
        response = self.client.patch(
            f"/api/movies/{self.movie.id}/",
            {"rating": 10.0, "vote_count": 999999, "tmdb_id": 1},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.movie.refresh_from_db()
        self.assertEqual(self.movie.rating, 7.5)
        self.assertEqual(self.movie.vote_count, 900)
        self.assertEqual(self.movie.tmdb_id, 1234)

    def test_tmdb_fields_ignored_on_create(self):
        response = self.client.post(
            "/api/movies/",
            {
                "title": "Manual Movie",
                "overview": "Added by hand.",
                "runtime": 90,
                "original_language": "en",
                "genres": [self.genre.id],
                "rating": 10.0,
                "vote_count": 5,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        movie = Movie.objects.get(title="Manual Movie")
        self.assertEqual(movie.rating, 0.0)
        self.assertEqual(movie.vote_count, 0)
