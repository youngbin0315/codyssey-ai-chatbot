from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal, TypedDict

from pydantic import BaseModel


class ChatStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"


# 질문을 먼저 저장한다. 답변은 완료 상태에서만 존재한다.
@dataclass(frozen=True)
class ChatTurn:
    id: int
    question: str
    answer: str | None
    created_at: datetime
    status: ChatStatus = ChatStatus.COMPLETED
    error_code: str | None = None


# 외부 AI에 보내는 메시지 한 건의 형식. DB는 질문·답변을 한 행에 저장하고, 요청을 만들 때 역할별 메시지로 나눈다.
class AIMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str


# 기록 API 응답 구조. 서비스 데이터와 별도로 JSON 직렬화를 담당한다.
class ChatRecordResponse(BaseModel):
    id: int
    question: str
    answer: str | None
    created_at: datetime
    status: ChatStatus
    error_code: str | None


class ChatHistoryResponse(BaseModel):
    items: list[ChatRecordResponse]
