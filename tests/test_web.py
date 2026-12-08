import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class AuthPageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        settings = Settings(
            database_path=Path(self.temp.name) / "test.sqlite3",
            session_secret="test-session-secret-for-pages",
            _env_file=None,
        )
        self.client = TestClient(create_app(settings))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def token_from(self, response) -> str:
        match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_login_and_signup_pages_render_with_csrf_and_shared_styles(self):
        for path, heading in (("/login", "로그인"), ("/signup", "회원가입")):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("<!doctype html>", response.text.lower())
                self.assertIn(heading, response.text)
                self.token_from(response)
                self.assertIn('/static/styles.css"', response.text)

        css = self.client.get("/static/styles.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn(".auth-form", css.text)

    def test_invalid_signup_input_shows_error_and_escapes_user_input(self):
        page = self.client.get("/signup")
        token = self.token_from(page)

        response = self.client.post(
            "/signup",
            data={"username": "<script>alert(1)</script>", "password": "a-long-password", "csrf_token": token},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn("아이디는 영문, 숫자, 밑줄로 3~32자", response.text)
        self.assertIn("&lt;script&gt;", response.text)
        self.assertNotIn("<script>alert(1)</script>", response.text)

    def test_login_failure_shows_message_and_escapes_submitted_username(self):
        page = self.client.get("/login")
        token = self.token_from(page)

        response = self.client.post(
            "/login",
            data={"username": "<script>alert(1)</script>", "password": "wrong-password", "csrf_token": token},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 401)
        self.assertIn("아이디 또는 비밀번호를 확인해 주세요.", response.text)
        self.assertIn("&lt;script&gt;", response.text)
        self.assertNotIn("<script>alert(1)</script>", response.text)
