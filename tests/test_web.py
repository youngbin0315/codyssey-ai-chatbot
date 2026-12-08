import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.config import Settings
from app.chat.contracts import ChatTurn
from app.chat.wiring import get_chat_backend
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


class FakeChatBackend:
    def __init__(self):
        self.history_by_user = {}
        self.history_calls = []

    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn:
        raise NotImplementedError

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]:
        self.history_calls.append((user_id, limit))
        return list(self.history_by_user.get(user_id, []))


class ChatPageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        settings = Settings(
            database_path=Path(self.temp.name) / "test.sqlite3",
            session_secret="test-session-secret-for-chat-pages",
            _env_file=None,
        )
        self.app = create_app(settings)
        self.backend = FakeChatBackend()
        self.app.dependency_overrides[get_chat_backend] = lambda: self.backend
        self.addCleanup(self.app.dependency_overrides.pop, get_chat_backend, None)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def csrf_from(self, response) -> str:
        match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
        self.assertIsNotNone(match)
        return match.group(1)

    def create_account(self, username: str) -> None:
        page = self.client.get("/signup")
        response = self.client.post(
            "/signup",
            data={
                "username": username,
                "password": "a-long-password",
                "csrf_token": self.csrf_from(page),
            },
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 303)

    def login_as(self, username: str) -> None:
        page = self.client.get("/login")
        response = self.client.post(
            "/login",
            data={
                "username": username,
                "password": "a-long-password",
                "csrf_token": self.csrf_from(page),
            },
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 303)

    def test_chat_renders_only_session_users_history_in_chronological_order(self):
        self.create_account("student_one")
        self.create_account("student_two")
        self.backend.history_by_user = {
            1: [
                ChatTurn(2, "새 질문", "새 답변", "2026-12-08T10:00:00Z"),
                ChatTurn(1, "이전 질문", "이전 답변", "2026-12-08T09:00:00Z"),
            ],
            2: [ChatTurn(3, "다른 사용자 기록", "보이면 안 돼요", "2026-12-08T11:00:00Z")],
        }
        self.login_as("student_one")

        response = self.client.get("/chat", follow_redirects=False)

        self.assertEqual(response.status_code, 200)
        self.assertIn('name="question"', response.text)
        self.assertIn('action="/chat"', response.text)
        self.csrf_from(response)
        self.assertLess(response.text.index("이전 질문"), response.text.index("새 질문"))
        self.assertLess(response.text.index("이전 답변"), response.text.index("새 답변"))
        self.assertNotIn("다른 사용자 기록", response.text)
        self.assertNotIn("보이면 안 돼요", response.text)
        self.assertEqual(self.backend.history_calls, [(1, 50)])

    def test_chat_redirects_unauthenticated_visitors_to_login(self):
        response = self.client.get("/chat", follow_redirects=False)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")
        self.assertEqual(self.backend.history_calls, [])
