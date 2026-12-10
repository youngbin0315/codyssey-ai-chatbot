import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi import FastAPI, HTTPException, Request

from app.chat.contracts import ChatError
from app.chat.ai_client import AIClient
from app.chat.repository import ChatRepository
from app.chat.service import ChatService
from app.chat.wiring import build_chat_backend, get_chat_backend
from app.config import Settings
from app.db import connect_db, init_db


# 실제 AI 서버에 요청하지 않고, 모의 응답으로 요청 형식·타임아웃·잘못된 응답 처리를 검증한다.
class AIClientTests(unittest.TestCase):
    def make_provider(
        self, handler, *, api_key="test-key", model="test-model", base_url="https://example.test/v1/"
    ):
        return AIClient(
            base_url=base_url,
            api_key=api_key,
            model=model,
            timeout_seconds=7,
            transport=httpx.MockTransport(handler),
        )

    def test_sends_model_messages_and_timeout(self):
        messages = [{"role": "user", "content": "FastAPI?"}]

        def respond(request):
            self.assertEqual(str(request.url), "https://example.test/v1/chat/completions")
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.headers["Authorization"], "Bearer test-key")
            self.assertEqual(request.extensions["timeout"]["read"], 7)
            self.assertEqual(json.loads(request.content), {"model": "test-model", "messages": messages})
            return httpx.Response(200, json={"choices": [{"message": {"content": " 답변 "}}]})

        self.assertEqual(self.make_provider(respond).complete(messages), "답변")

    def test_codyssey_claude_uses_anthropic_messages(self):
        messages = [{"role": "user", "content": "FastAPI?"}]

        def respond(request):
            self.assertEqual(str(request.url), "https://copa.codyssey.kr/v1/messages")
            self.assertEqual(request.headers["Authorization"], "Bearer test-key")
            self.assertEqual(request.headers["anthropic-version"], "2023-06-01")
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], "claude-haiku-4")
            self.assertEqual(payload["messages"], messages)
            self.assertGreater(payload["max_tokens"], 0)
            return httpx.Response(200, json={"content": [
                {"type": "thinking", "thinking": "internal"},
                {"type": "text", "text": " 첫 답변"},
                {"type": "text", "text": " 이어짐 "},
            ]})

        provider = self.make_provider(
            respond, model="claude-haiku-4", base_url="https://copa.codyssey.kr/v1"
        )
        self.assertEqual(provider.complete(messages), "첫 답변 이어짐")

    def test_unconfigured_ai_does_not_send_request(self):
        for missing in ({"api_key": " "}, {"model": ""}):
            with self.subTest(missing=missing):
                provider = self.make_provider(lambda _: self.fail("unexpected HTTP request"), **missing)
                with self.assertRaises(ChatError) as error:
                    provider.complete([])
                self.assertEqual((error.exception.code, error.exception.status_code), ("AI_UNCONFIGURED", 503))

    def test_timeout_preserves_safe_error_contract(self):
        def respond(request):
            raise httpx.ReadTimeout("internal timeout detail", request=request)

        with self.assertRaises(ChatError) as error:
            self.make_provider(respond).complete([])
        self.assertEqual((error.exception.code, error.exception.status_code), ("AI_TIMEOUT", 504))
        self.assertNotIn("internal timeout detail", error.exception.message)

    def test_unsuccessful_or_unreadable_ai_response(self):
        for response in (
            httpx.Response(503, text="internal provider error"),
            httpx.Response(200, text="invalid JSON"),
            httpx.Response(200, json={"choices": []}),
            httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
            httpx.Response(200, json={"choices": [{"message": {"content": " "}}]}),
        ):
            with self.subTest(status=response.status_code, body=response.text):
                with self.assertRaises(ChatError) as error:
                    self.make_provider(lambda _: response).complete([])
                self.assertEqual((error.exception.code, error.exception.status_code), ("AI_FAILURE", 502))
                self.assertNotIn("internal provider error", error.exception.message)


# 테스트마다 임시 SQLite로 사용자별 문맥, 기존 기록 호환성, 실패 시 저장과 로그를 검증한다.
class ChatServiceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "chat.sqlite3"
        init_db(self.path)
        with connect_db(self.path) as connection:
            connection.executemany(
                "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
                [(1, "first", "fixture"), (2, "second", "fixture")],
            )
        self.repository = ChatRepository(self.path)

    def test_stores_answers_and_sends_only_the_users_latest_turns_in_order(self):
        calls = []

        def complete(messages):
            calls.append(messages)
            return f"답변 {len(calls)}"

        backend = ChatService(self.repository, complete, history_turns=2)
        backend.ask(user_id=1, question="첫 질문", request_id="first")
        second = backend.ask(user_id=1, question="둘째 질문", request_id="second")
        backend.ask(user_id=2, question="다른 계정 질문", request_id="other")
        third = backend.ask(user_id=1, question="셋째 질문", request_id="third")
        fourth = backend.ask(user_id=1, question="  직전에 무엇을 물었어?  ", request_id="fourth")

        self.assertEqual(calls[2], [{"role": "user", "content": "다른 계정 질문"}])
        self.assertEqual(
            calls[4],
            [
                {"role": "user", "content": second.question},
                {"role": "assistant", "content": second.answer},
                {"role": "user", "content": third.question},
                {"role": "assistant", "content": third.answer},
                {"role": "user", "content": fourth.question},
            ],
        )
        self.assertEqual(fourth.question, "직전에 무엇을 물었어?")
        self.assertEqual(fourth.answer, "답변 5")
        self.assertIsInstance(fourth.created_at, datetime)
        self.assertEqual(fourth.created_at.tzinfo, UTC)
        self.assertEqual(backend.history(user_id=1, limit=2), [fourth, third])
        self.assertEqual([turn.question for turn in backend.history(user_id=2)], ["다른 계정 질문"])

    def test_reads_existing_sqlite_rows_and_writes_compatible_records(self):
        with connect_db(self.path) as connection:
            connection.execute(
                """
                INSERT INTO chat_logs (user_id, question, answer, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (1, "이전 질문", "이전 답변", "2026-12-07T10:00:00.000Z"),
            )

        existing = self.repository.history(user_id=1, limit=10)[0]
        self.assertEqual(existing.created_at, datetime(2026, 12, 7, 10, tzinfo=UTC))
        self.assertEqual(existing.question, "이전 질문")
        new = self.repository.save(user_id=1, question="새 질문", answer="새 답변")

        with connect_db(self.path) as connection:
            row = connection.execute(
                "SELECT user_id, question, answer, created_at FROM chat_logs WHERE id = ?",
                (new.id,),
            ).fetchone()
        self.assertEqual(tuple(row)[:3], (1, "새 질문", "새 답변"))
        self.assertEqual(datetime.fromisoformat(row["created_at"]), new.created_at)
        self.assertEqual(ChatRepository(self.path).history(user_id=1, limit=10), [new, existing])

    def test_caps_history_at_fifty(self):
        for number in range(51):
            self.repository.save(user_id=1, question=str(number), answer="답변")
        backend = ChatService(self.repository, lambda _: "unused", history_turns=3)
        records = backend.history(user_id=1, limit=100)
        self.assertEqual(len(records), 50)
        self.assertEqual((records[0].question, records[-1].question), ("50", "1"))

    def test_empty_and_oversized_questions_do_not_call_ai_or_write(self):
        backend = ChatService(self.repository, lambda _: self.fail("AI was called"), history_turns=3)
        for question in ("", " \t\n ", "가" * 2_001):
            with self.subTest(length=len(question)), self.assertRaises(ChatError) as error:
                backend.ask(user_id=1, question=question, request_id="invalid")
            self.assertEqual((error.exception.code, error.exception.status_code), ("INVALID_QUESTION", 422))
        self.assertEqual(backend.history(user_id=1), [])

    def test_ai_failure_leaves_no_chat_and_logs_request_id(self):
        def fail(_):
            raise ChatError("AI_TIMEOUT", "다시 시도해 주세요.", 504)

        backend = ChatService(self.repository, fail, history_turns=3)
        with self.assertLogs("uvicorn.error.chat") as captured, self.assertRaises(ChatError) as error:
            backend.ask(user_id=1, question="비공개 질문", request_id="failed-ai")
        self.assertEqual(error.exception.code, "AI_TIMEOUT")
        self.assertEqual(backend.history(user_id=1), [])
        joined = "\n".join(captured.output)
        self.assertIn("ai_call_failure request_id=failed-ai user_id=1", joined)
        self.assertIn("code=AI_TIMEOUT", joined)
        self.assertNotIn("db_save_", joined)
        self.assertNotIn("비공개 질문", joined)

    def test_invalid_foreign_key_returns_db_save_failure(self):
        backend = ChatService(self.repository, lambda _: "비공개 답변", history_turns=3)
        with self.assertLogs("uvicorn.error.chat") as captured, self.assertRaises(ChatError) as error:
            backend.ask(user_id=99, question="질문", request_id="failed-save")
        self.assertEqual((error.exception.code, error.exception.status_code), ("DB_SAVE_FAILURE", 500))
        joined = "\n".join(captured.output)
        self.assertIn("db_save_failure request_id=failed-save user_id=99", joined)
        self.assertNotIn("db_save_success", joined)
        self.assertNotIn("비공개 답변", joined)
        self.assertEqual(backend.history(user_id=99), [])

    def test_db_read_failure_stops_ai_and_keeps_request_id(self):
        with connect_db(self.path) as connection:
            connection.execute("DROP TABLE chat_logs")
        backend = ChatService(self.repository, lambda _: self.fail("AI was called"), history_turns=3)
        with self.assertLogs("uvicorn.error.chat") as captured, self.assertRaises(ChatError) as error:
            backend.ask(user_id=1, question="질문", request_id="failed-read")
        self.assertEqual((error.exception.code, error.exception.status_code), ("DB_READ_FAILURE", 500))
        self.assertIn("db_read_failure request_id=failed-read user_id=1", captured.output[-1])

    def test_success_logs_all_stages_without_chat_content(self):
        backend = ChatService(self.repository, lambda _: "비공개 응답", history_turns=3)
        question = "나" * 2_000
        with self.assertLogs("uvicorn.error.chat") as captured:
            turn = backend.ask(user_id=1, question=question, request_id="successful-turn")
        self.assertEqual(len(turn.question), 2_000)
        self.assertEqual(
            [record.getMessage().split()[0] for record in captured.records],
            ["request_received", "ai_call_start", "ai_call_success", "db_save_success"],
        )
        for record in captured.records:
            self.assertIn("request_id=successful-turn user_id=1", record.getMessage())
            self.assertNotIn(question, record.getMessage())
            self.assertNotIn("비공개 응답", record.getMessage())

    def test_wiring_allows_history_without_configured_ai(self):
        app = FastAPI()
        request = Request({"type": "http", "app": app})
        with self.assertRaises(HTTPException) as error:
            get_chat_backend(request)
        self.assertEqual(error.exception.status_code, 503)

        app.state.chat_backend = build_chat_backend(
            Settings(database_path=self.path, ai_api_key="", ai_model="", _env_file=None)
        )
        backend = get_chat_backend(request)
        with self.assertLogs("uvicorn.error.chat"), self.assertRaises(ChatError) as error:
            backend.ask(user_id=1, question="질문", request_id="missing-config")
        self.assertEqual((error.exception.code, error.exception.status_code), ("AI_UNCONFIGURED", 503))
        self.assertEqual(backend.history(user_id=1), [])
