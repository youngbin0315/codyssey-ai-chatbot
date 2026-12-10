from dataclasses import dataclass
from typing import Literal, TypedDict


@dataclass(frozen=True)
class ChatTurn:
    id: int
    question: str
    answer: str
    created_at: str


class AIMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str
