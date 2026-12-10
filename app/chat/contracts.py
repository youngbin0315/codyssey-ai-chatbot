from dataclasses import dataclass
from typing import Protocol

# Keep the shared import path available to existing web routes and callers.
from app.chat.exceptions import ChatError as ChatError


@dataclass(frozen=True)
class ChatTurn:
    id: int
    question: str
    answer: str
    created_at: str


class ChatBackend(Protocol):
    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn: ...

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]: ...
