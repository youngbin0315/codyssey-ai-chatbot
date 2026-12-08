import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.config import Settings
from app.chat.contracts import ChatTurn
from app.chat.wiring import get_chat_backend
from app.db import connect_db
from app.main import create_app


class EmptyChatBackend:
    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn:
        raise NotImplementedError

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]:
        return []


class SignupTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        settings = Settings(
            database_path=Path(self.temp.name) / "test.sqlite3",
            session_secret="test-session-secret-for-signup",
            _env_file=None,
        )
        self.app = create_app(settings)
        self.app.dependency_overrides[get_chat_backend] = EmptyChatBackend
        self.addCleanup(self.app.dependency_overrides.pop, get_chat_backend, None)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def csrf_token(self) -> str:
        response = self.client.get("/signup")
        self.assertEqual(response.status_code, 200)
        match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
        self.assertIsNotNone(match)
        return match.group(1)

    def token_from(self, path: str) -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
        self.assertIsNotNone(match)
        return match.group(1)

    def create_account(self) -> None:
        response = self.submit_signup("student_1", "a-long-password")
        self.assertEqual(response.status_code, 303)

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

    def test_login_replaces_csrf_token_and_session_persists_on_protected_page(self):
        self.create_account()
        old_token = self.token_from("/login")

        response = self.client.post(
            "/login",
            data={"username": "student_1", "password": "a-long-password", "csrf_token": old_token},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/chat")
        chat_response = self.client.get("/chat", follow_redirects=False)
        self.assertEqual(chat_response.status_code, 200)
        new_token = re.search(r'name="csrf_token" value="([^"]+)"', chat_response.text).group(1)
        self.assertNotEqual(old_token, new_token)

    def test_logout_clears_session_and_invalid_csrf_is_rejected(self):
        self.create_account()
        token = self.token_from("/login")
        self.client.post(
            "/login",
            data={"username": "student_1", "password": "a-long-password", "csrf_token": token},
            follow_redirects=False,
        )
        logout_token = self.token_from("/chat")

        invalid = self.client.post("/logout", data={"csrf_token": "invalid"}, follow_redirects=False)
        self.assertEqual(invalid.status_code, 403)
        self.assertEqual(self.client.get("/chat", follow_redirects=False).status_code, 200)

        response = self.client.post(
            "/logout", data={"csrf_token": logout_token}, follow_redirects=False
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")
        protected = self.client.get("/chat", follow_redirects=False)
        self.assertEqual(protected.status_code, 303)
        self.assertEqual(protected.headers["location"], "/login")

