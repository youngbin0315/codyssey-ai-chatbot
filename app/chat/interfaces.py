from typing import Protocol

from app.chat.schemas import ChatTurn


# 웹 라우터가 기대하는 호출 규칙. 같은 ask와 history를 제공하면 테스트에서 대체 구현을 넣을 수 있다.
class ChatBackend(Protocol):
    def ask(self, *, user_id: int, question: str, request_id: str) -> ChatTurn: ...

    def history(self, *, user_id: int, limit: int = 50) -> list[ChatTurn]: ...
