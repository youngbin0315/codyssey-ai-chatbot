import sqlite3
from collections.abc import Callable

from app.chat.contracts import ChatError, ChatTurn
from app.chat.provider import Message
from app.chat.repository import ChatRepository

MAX_QUESTION_LENGTH = 2_000
MAX_HISTORY_LENGTH = 50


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
        try:
            return self.repository.history(
                user_id=user_id,
                limit=max(0, min(limit, MAX_HISTORY_LENGTH)),
            )
        except sqlite3.Error as exc:
            raise ChatError("DB_READ_FAILURE", "대화 기록을 불러오지 못했어요.", 500) from exc

    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn:
        question = question.strip()
        if not 1 <= len(question) <= MAX_QUESTION_LENGTH:
            raise ChatError(
                "INVALID_QUESTION", "질문을 1자 이상 2,000자 이하로 입력해 주세요.", 422
            )

        recent_turns = self.history(user_id=user_id, limit=self.history_turns)
        messages: list[Message] = []
        for turn in reversed(recent_turns):
            messages.extend(
                [
                    {"role": "user", "content": turn.question},
                    {"role": "assistant", "content": turn.answer},
                ]
            )
        messages.append({"role": "user", "content": question})
        answer = self.complete(messages)

        try:
            return self.repository.save(user_id=user_id, question=question, answer=answer)
        except sqlite3.Error as exc:
            raise ChatError("DB_SAVE_FAILURE", "대화를 저장하지 못했어요. 다시 시도해 주세요.", 500) from exc
