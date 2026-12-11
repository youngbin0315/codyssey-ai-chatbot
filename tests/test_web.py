import re
import html
import unittest
from datetime import UTC, datetime
from uuid import UUID
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.chat.contracts import ChatError, ChatTurn
from app.chat.schemas import ChatStatus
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
        self.history_error = None
        self.ask_calls = []
        self.ask_error = None

    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn:
        self.ask_calls.append((user_id, question, request_id))
        if self.ask_error is not None:
            raise self.ask_error
        return ChatTurn(10, question, "테스트 답변", datetime(2026, 12, 8, 12, tzinfo=UTC))

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]:
        self.history_calls.append((user_id, limit))
        if self.history_error is not None:
            raise self.history_error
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
                ChatTurn(2, "새 질문", "새 답변", datetime(2026, 12, 8, 10, tzinfo=UTC)),
                ChatTurn(1, "이전 질문", "이전 답변", datetime(2026, 12, 8, 9, tzinfo=UTC)),
            ],
            2: [ChatTurn(3, "다른 사용자 기록", "보이면 안 돼요", datetime(2026, 12, 8, 11, tzinfo=UTC))],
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
        self.assertIn('datetime="2026-12-08T10:00:00+00:00"', response.text)
        self.assertEqual(self.backend.history_calls, [(1, 50)])

    def test_chat_redirects_unauthenticated_visitors_to_login(self):
        response = self.client.get("/chat", follow_redirects=False)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/login")
        self.assertEqual(self.backend.history_calls, [])

    def test_question_submission_calls_backend_and_redirects(self):
        self.create_account("student_one")
        self.login_as("student_one")
        page = self.client.get("/chat")
        token = self.csrf_from(page)

        response = self.client.post(
            "/chat",
            data={"question": "FastAPI란 무엇인가요?", "csrf_token": token},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/chat")
        self.assertEqual(len(self.backend.ask_calls), 1)
        user_id, question, request_id = self.backend.ask_calls[0]
        self.assertEqual((user_id, question), (1, "FastAPI란 무엇인가요?"))
        UUID(request_id)

    def test_question_submission_rejects_invalid_csrf(self):
        self.create_account("student_one")
        self.login_as("student_one")

        response = self.client.post(
            "/chat",
            data={"question": "질문", "csrf_token": "invalid"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn("요청을 확인할 수 없어요", response.text)
        self.assertEqual(self.backend.ask_calls, [])

    def test_chat_records_api_requires_login(self):
        self.app.dependency_overrides.pop(get_chat_backend)
        response = self.client.get("/api/me/chats")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json(), {"detail": "로그인이 필요해요."})
        self.assertEqual(self.backend.history_calls, [])

    def test_chat_records_api_uses_session_user_and_returns_latest_fifty_in_contract_shape(self):
        self.create_account("student_one")
        self.create_account("student_two")
        self.backend.history_by_user = {
            1: [
                ChatTurn(
                    id=index,
                    question=f"question {index}",
                    answer=f"answer {index}",
                    created_at=datetime(2026, 12, 7, 10, index % 60, tzinfo=UTC),
                )
                for index in range(60, 0, -1)
            ],
            2: [ChatTurn(99, "other user's question", "private answer", datetime(2026, 12, 7, tzinfo=UTC))],
        }
        self.login_as("student_one")

        response = self.client.get("/api/me/chats?user_id=2")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(set(payload), {"items"})
        self.assertEqual(len(payload["items"]), 50)
        self.assertEqual(
            set(payload["items"][0]), {"id", "question", "answer", "created_at", "status", "error_code"}
        )
        self.assertEqual(payload["items"][0], {
            "id": 60,
            "question": "question 60",
            "answer": "answer 60",
            "created_at": "2026-12-07T10:00:00Z",
            "status": "completed",
            "error_code": None,
        })
        self.assertEqual(payload["items"][-1]["id"], 11)
        self.assertNotIn("private answer", response.text)
        self.assertEqual(self.backend.history_calls, [(1, 50)])

    def test_chat_records_api_returns_generic_500_on_history_failure(self):
        self.create_account("student_one")
        self.login_as("student_one")
        self.backend.history_error = RuntimeError("C:/private/path API_KEY=secret")

        response = self.client.get("/api/me/chats")

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("C:/private/path", response.text)
        self.assertNotIn("API_KEY", response.text)
        self.assertNotIn("secret", response.text)

    def test_real_backend_keeps_failed_question_after_reload_and_retry(self):
        # 실제 서비스·저장소를 사용하되 웹 의존성 하나만 교체한다. 외부 AI 호출은 모의 처리한다.
        backend = self.app.state.chat_backend
        self.app.dependency_overrides[get_chat_backend] = lambda: backend
        self.create_account("student_one")
        self.login_as("student_one")
        question = '<script>alert("private")</script> & 질문'
        token = self.csrf_from(self.client.get("/chat"))
        with patch.object(backend, "complete", side_effect=ChatError("AI_TIMEOUT", "private provider detail", 504)):
            response = self.client.post("/chat", data={"question": question, "csrf_token": token})
        self.assertEqual(response.status_code, 504)
        page = self.client.get("/chat")
        self.assertIn("질문은 저장되어 있습니다", page.text)
        self.assertNotIn("<script>", page.text)
        self.assertNotIn("private provider detail", page.text)
        retry_question = re.search(r'name="question" value="([^"]+)"', page.text)
        self.assertIsNotNone(retry_question)
        self.assertEqual(html.unescape(retry_question.group(1)), question)
        record = self.client.get("/api/me/chats").json()["items"][0]
        self.assertEqual((record["status"], record["answer"], record["error_code"]),
                         ("failed", None, "AI_TIMEOUT"))

        # 재시도 폼도 CSRF 검증을 통과해야 한다.
        rejected = self.client.post("/chat", data={"question": question, "csrf_token": "invalid"})
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(len(backend.history(user_id=1)), 1)
        with patch.object(backend, "complete", return_value="재시도 성공") as complete:
            response = self.client.post("/chat", data={"question": html.unescape(retry_question.group(1)),
                                                      "csrf_token": self.csrf_from(page)}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        complete.assert_called_once_with([{"role": "user", "content": question}])
        records = self.client.get("/api/me/chats").json()["items"]
        self.assertEqual([record["status"] for record in records], ["completed", "failed"])
        self.assertIn("재시도 성공", self.client.get("/chat").text)

    def test_pending_is_visible_in_page_and_api_and_is_private(self):
        backend = self.app.state.chat_backend
        self.app.dependency_overrides[get_chat_backend] = lambda: backend
        self.create_account("student_one")
        self.create_account("student_two")
        backend.repository.create_pending(user_id=1, question="내 대기 질문")
        backend.repository.create_pending(user_id=2, question="타인 대기 질문")
        self.login_as("student_one")
        page = self.client.get("/chat")
        self.assertIn("답변 대기 중", page.text)
        self.assertIn("내 대기 질문", page.text)
        self.assertNotIn("타인 대기 질문", page.text)
        records = self.client.get("/api/me/chats?user_id=2").json()["items"]
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0]["status"], records[0]["answer"], records[0]["error_code"]),
                         ("pending", None, None))

    def test_backend_errors_use_fixed_status_and_safe_messages(self):
        error_cases = (
            ("INVALID_QUESTION", 422, "질문은 공백을 제외하고 1~2,000자로 입력해 주세요."),
            ("AI_UNCONFIGURED", 503, "AI 기능이 아직 설정되지 않았어요."),
            ("AI_FAILURE", 502, "답변을 가져오지 못했어요. 잠시 후 다시 시도해 주세요."),
            ("AI_TIMEOUT", 504, "응답 시간이 초과됐어요. 다시 시도해 주세요."),
            ("DB_SAVE_FAILURE", 500, "요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요."),
        )
        self.create_account("student_one")
        self.login_as("student_one")

        for code, expected_status, safe_message in error_cases:
            with self.subTest(code=code):
                self.backend.ask_error = ChatError(
                    code, "C:/private/path AI_API_KEY=top-secret", status_code=500
                )
                page = self.client.get("/chat")
                response = self.client.post(
                    "/chat",
                    data={"question": "test question", "csrf_token": self.csrf_from(page)},
                    follow_redirects=False,
                )

                self.assertEqual(response.status_code, expected_status)
                self.assertIn(safe_message, response.text)
                self.assertNotIn("C:/private/path", response.text)
                self.assertNotIn("AI_API_KEY", response.text)
                self.assertNotIn("top-secret", response.text)
