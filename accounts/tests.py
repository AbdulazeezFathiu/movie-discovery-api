from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()

REGISTER_URL = "/api/auth/register/"
LOGIN_URL = "/api/auth/login/"
PROFILE_URL = "/api/auth/profile/"
REFRESH_URL = "/api/auth/token/refresh/"


class RegistrationTests(APITestCase):

    def payload(self, **overrides):
        data = {
            "username": "newuser",
            "email": "new@example.com",
            "password": "StrongPassword123!",
            "password2": "StrongPassword123!",
        }
        data.update(overrides)
        return data

    def test_register_success(self):
        response = self.client.post(
            REGISTER_URL, self.payload(), format="json", secure=True
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["username"], "newuser")
        self.assertNotIn("password", response.data)

        user = User.objects.get(username="newuser")
        self.assertTrue(user.check_password("StrongPassword123!"))

    def test_duplicate_username_is_case_insensitive(self):
        User.objects.create_user(
            username="NewUser", password="StrongPassword123!"
        )

        response = self.client.post(
            REGISTER_URL, self.payload(), format="json", secure=True
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )
        self.assertIn("username", response.data)

    def test_duplicate_email(self):
        User.objects.create_user(
            username="someone",
            email="NEW@example.com",
            password="StrongPassword123!",
        )

        response = self.client.post(
            REGISTER_URL, self.payload(), format="json", secure=True
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )
        self.assertIn("email", response.data)

    def test_passwords_must_match(self):
        response = self.client.post(
            REGISTER_URL,
            self.payload(password2="DifferentPassword123!"),
            format="json",
            secure=True,
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )
        self.assertFalse(User.objects.filter(username="newuser").exists())

    def test_weak_password_rejected(self):
        response = self.client.post(
            REGISTER_URL,
            self.payload(password="12345678", password2="12345678"),
            format="json",
            secure=True,
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )
        self.assertIn("password", response.data)

    def test_email_required(self):
        data = self.payload()
        del data["email"]

        response = self.client.post(
            REGISTER_URL, data, format="json", secure=True
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )


class ProfileAndTokenTests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="profileuser",
            email="profile@example.com",
            password="StrongPassword123!",
        )

    def login(self):
        response = self.client.post(
            LOGIN_URL,
            {"username": "profileuser", "password": "StrongPassword123!"},
            format="json",
            secure=True,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.data

    def test_profile_requires_authentication(self):
        response = self.client.get(PROFILE_URL, secure=True)

        self.assertEqual(
            response.status_code, status.HTTP_401_UNAUTHORIZED
        )

    def test_profile_with_access_token(self):
        tokens = self.login()

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens['access']}"
        )
        response = self.client.get(PROFILE_URL, secure=True)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data,
            {
                "id": self.user.id,
                "username": "profileuser",
                "email": "profile@example.com",
            },
        )

    def test_invalid_token_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")
        response = self.client.get(PROFILE_URL, secure=True)

        self.assertEqual(
            response.status_code, status.HTTP_401_UNAUTHORIZED
        )

    def test_refresh_token_returns_new_access_token(self):
        tokens = self.login()

        response = self.client.post(
            REFRESH_URL,
            {"refresh": tokens["refresh"]},
            format="json",
            secure=True,
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
