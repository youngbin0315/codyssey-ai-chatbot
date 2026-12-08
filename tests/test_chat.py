import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from app.chat.contracts import ChatError
from app.chat.provider import AIProvider
from app.chat.repository import ChatRepository
from app.chat.service import ChatService
from app.db import connect_db, init_db


class AIProviderTests(unittest.TestCase):
    def make_provider(self, handler, *, api_key="test-key", model="test-model"):
        return AIProvider(
            base_url="https://example.test/v1/",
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
        self.assertTrue(fourth.created_at.endswith("Z"))
        self.assertEqual(backend.history(user_id=1, limit=2), [fourth, third])
        self.assertEqual([turn.question for turn in backend.history(user_id=2)], ["다른 계정 질문"])

    def test_caps_history_at_fifty(self):
        for number in range(51):
            self.repository.save(user_id=1, question=str(number), answer="답변")
        backend = ChatService(self.repository, lambda _: "unused", history_turns=3)
        records = backend.history(user_id=1, limit=100)
        self.assertEqual(len(records), 50)
        self.assertEqual((records[0].question, records[-1].question), ("50", "1"))
