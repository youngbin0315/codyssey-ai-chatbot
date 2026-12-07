from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ChatTurn:
    id: int
    question: str
    answer: str
    created_at: str


class ChatError(Exception):
    """A safe error that can be shown to the user."""

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class ChatBackend(Protocol):
    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn: ...

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]: ...
