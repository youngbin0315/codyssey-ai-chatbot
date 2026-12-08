import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import connect_db
from app.main import create_app


class SignupTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        settings = Settings(
            database_path=Path(self.temp.name) / "test.sqlite3",
            session_secret="test-session-secret-for-signup",
            _env_file=None,
        )
        self.client = TestClient(create_app(settings))
        self.addCleanup(self.client.close)

    def csrf_token(self) -> str:
        response = self.client.get("/signup")
        self.assertEqual(response.status_code, 200)
        match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
        self.assertIsNotNone(match)
        return match.group(1)

    def submit_signup(self, username: str, password: str, token: str | None = None):
        return self.client.post(
            "/signup",
            data={
                "username": username,
                "password": password,
                "csrf_token": token if token is not None else self.csrf_token(),
            },
            follow_redirects=False,
        )

    def test_signup_stores_argon2_hash_and_redirects_to_login(self):
        response = self.submit_signup("student_1", "a-long-password")

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")
        with connect_db(Path(self.temp.name) / "test.sqlite3") as connection:
            row = connection.execute(
                "SELECT username, password_hash FROM users WHERE username = ?",
                ("student_1",),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertTrue(row["password_hash"].startswith("$argon2"))
        self.assertNotEqual(row["password_hash"], "a-long-password")

    def test_duplicate_username_returns_conflict(self):
        token = self.csrf_token()
        self.assertEqual(self.submit_signup("student_1", "a-long-password", token).status_code, 303)

        response = self.submit_signup("student_1", "another-password", token)

        self.assertEqual(response.status_code, 409)
        self.assertIn("이미 사용 중", response.text)
        with connect_db(Path(self.temp.name) / "test.sqlite3") as connection:
            rows = connection.execute(
                "SELECT COUNT(*) AS count FROM users WHERE username = ?", ("student_1",)
            ).fetchone()
        self.assertEqual(rows["count"], 1)

    def test_invalid_username_and_password_return_unprocessable_entity(self):
        for username, password in (("ab", "a-long-password"), ("bad name", "a-long-password"), ("valid_name", "short")):
            with self.subTest(username=username, password=password):
                response = self.submit_signup(username, password)
                self.assertEqual(response.status_code, 422)

        with connect_db(Path(self.temp.name) / "test.sqlite3") as connection:
            count = connection.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
        self.assertEqual(count, 0)

    def test_missing_or_invalid_csrf_token_returns_forbidden(self):
        self.client.get("/signup")
        response = self.submit_signup("student_1", "a-long-password", "invalid-token")

        self.assertEqual(response.status_code, 403)
        with connect_db(Path(self.temp.name) / "test.sqlite3") as connection:
            count = connection.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
        self.assertEqual(count, 0)

