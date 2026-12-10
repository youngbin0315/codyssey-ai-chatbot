from collections.abc import Callable

from app.chat.repository import ChatRepository
from app.chat.telemetry import ChatRequestLog
from app.chat.turn_policy import build_messages, validate_question
from app.chat.types import AIMessage, ChatTurn

MAX_HISTORY_LENGTH = 50


class ChatService:
    def __init__(
        self,
        repository: ChatRepository,
        complete: Callable[[list[AIMessage]], str],
        *,
        history_turns: int,
    ) -> None:
        self.repository = repository
        self.complete = complete
        self.history_turns = max(0, min(history_turns, MAX_HISTORY_LENGTH))

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]:
        with ChatRequestLog(user_id).db_operation("read"):
            return self.repository.history(
                user_id=user_id, limit=max(0, min(limit, MAX_HISTORY_LENGTH))
            )

    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn:
        log = ChatRequestLog(user_id, request_id)
        log.received()
        question = validate_question(question)

        with log.db_operation("read"):
            recent_turns = self.repository.history(user_id=user_id, limit=self.history_turns)
        messages = build_messages(question, recent_turns)

        with log.ai_call():
            answer = self.complete(messages)

        with log.db_operation("save"):
            turn = self.repository.save(user_id=user_id, question=question, answer=answer)
        log.saved(turn.id)
        return turn
