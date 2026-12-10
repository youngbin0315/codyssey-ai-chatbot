from dataclasses import dataclass
from datetime import datetime
from typing import Literal, TypedDict


# DB에서 읽었거나 저장한 질문·답변 한 쌍. frozen으로 만든 뒤에는 필드를 바꿀 수 없다.
@dataclass(frozen=True)
class ChatTurn:
    id: int
    question: str
    answer: str
    created_at: datetime


# 외부 AI에 보내는 메시지 한 건의 형식. DB는 질문·답변을 한 행에 저장하고, 요청을 만들 때 역할별 메시지로 나눈다.
class AIMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str
