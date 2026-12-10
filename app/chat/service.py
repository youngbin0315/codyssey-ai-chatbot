import logging
import sqlite3
from collections.abc import Callable
from time import perf_counter

from app.chat.contracts import ChatTurn
from app.chat.exceptions import ChatError
from app.chat.provider import Message
from app.chat.repository import ChatRepository

MAX_QUESTION_LENGTH = 2_000
MAX_HISTORY_LENGTH = 50
logger = logging.getLogger("uvicorn.error.chat")


class ChatService:
    def __init__(
        self,
        repository: ChatRepository,
        complete: Callable[[list[Message]], str],
        *,
        history_turns: int,
    ) -> None:
        self.repository = repository
        self.complete = complete
        self.history_turns = history_turns

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]:
        return self._read_history(user_id=user_id, limit=limit)

    def _read_history(
        self, *, user_id: int, limit: int, request_id: str | None = None
    ) -> list[ChatTurn]:
        try:
            return self.repository.history(
                user_id=user_id,
                limit=max(0, min(limit, MAX_HISTORY_LENGTH)),
            )
        except sqlite3.Error as exc:
            logger.error(
                "db_read_failure request_id=%s user_id=%s error_type=%s",
                request_id,
                user_id,
                type(exc).__name__,
            )
            raise ChatError("DB_READ_FAILURE", "대화 기록을 불러오지 못했어요.", 500) from exc

    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn:
        logger.info("request_received request_id=%s user_id=%s", request_id, user_id)
        question = question.strip()
        if not 1 <= len(question) <= MAX_QUESTION_LENGTH:
            raise ChatError(
                "INVALID_QUESTION", "질문을 1자 이상 2,000자 이하로 입력해 주세요.", 422
            )

        recent_turns = self._read_history(
            user_id=user_id, limit=self.history_turns, request_id=request_id
        )
        messages: list[Message] = []
        for turn in reversed(recent_turns):
            messages.extend(
                [
                    {"role": "user", "content": turn.question},
                    {"role": "assistant", "content": turn.answer},
                ]
            )
        messages.append({"role": "user", "content": question})
        answer = self._call_ai(messages, user_id=user_id, request_id=request_id)

        try:
            turn = self.repository.save(user_id=user_id, question=question, answer=answer)
        except sqlite3.Error as exc:
            logger.error(
                "db_save_failure request_id=%s user_id=%s error_type=%s",
                request_id,
                user_id,
                type(exc).__name__,
            )
            raise ChatError("DB_SAVE_FAILURE", "대화를 저장하지 못했어요. 다시 시도해 주세요.", 500) from exc

        logger.info(
            "db_save_success request_id=%s user_id=%s chat_id=%s", request_id, user_id, turn.id
        )
        return turn

    def _call_ai(self, messages: list[Message], *, user_id: int, request_id: str) -> str:
        logger.info("ai_call_start request_id=%s user_id=%s", request_id, user_id)
        started = perf_counter()
        try:
            answer = self.complete(messages)
        except ChatError as exc:
            logger.warning(
                "ai_call_failure request_id=%s user_id=%s latency_ms=%.0f code=%s",
                request_id,
                user_id,
                (perf_counter() - started) * 1_000,
                exc.code,
            )
            raise

        logger.info(
            "ai_call_success request_id=%s user_id=%s latency_ms=%.0f",
            request_id,
            user_id,
            (perf_counter() - started) * 1_000,
        )
        return answer
