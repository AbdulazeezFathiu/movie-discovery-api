from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase

from .throttles import SearchRateThrottle


@patch.object(SearchRateThrottle, "THROTTLE_RATES", {"search": "3/minute"})
class SearchRateLimitTests(APITestCase):

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @patch("movies.views.semantic_movie_search", return_value=[])
    def test_semantic_search_is_rate_limited(self, mock_search):
        url = "/api/movies/semantic-search/"

        for _ in range(3):
            response = self.client.get(url, {"q": "space"}, secure=True)
            self.assertEqual(response.status_code, 200)

        response = self.client.get(url, {"q": "space"}, secure=True)
        self.assertEqual(response.status_code, 429)

    @patch("movies.views.hybrid_movie_search", return_value=[])
    def test_hybrid_search_is_rate_limited(self, mock_search):
        url = "/api/movies/hybrid-search/"

        for _ in range(3):
            response = self.client.get(url, {"q": "space"}, secure=True)
            self.assertEqual(response.status_code, 200)

        response = self.client.get(url, {"q": "space"}, secure=True)
        self.assertEqual(response.status_code, 429)

    def test_movie_list_is_not_rate_limited(self):
        for _ in range(5):
            response = self.client.get("/api/movies/", secure=True)
            self.assertEqual(response.status_code, 200)
