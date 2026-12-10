from typing import Protocol

from app.chat.types import ChatTurn


class ChatBackend(Protocol):
    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn: ...

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]: ...
