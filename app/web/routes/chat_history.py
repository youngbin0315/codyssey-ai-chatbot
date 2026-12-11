from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from app.chat.contracts import ChatBackend
from app.chat.wiring import get_chat_backend
from app.chat.types import ChatStatus


router = APIRouter()


class ChatRecordResponse(BaseModel):
    id: int
    question: str
    answer: str | None
    created_at: datetime
    status: ChatStatus
    error_code: str | None


class ChatHistoryResponse(BaseModel):
    items: list[ChatRecordResponse]


def require_api_user_id(request: Request) -> int:
    user_id = request.session.get("user_id")
    if isinstance(user_id, int) and not isinstance(user_id, bool) and user_id > 0:
        return user_id
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="로그인이 필요해요.",
    )


@router.get("/api/me/chats", response_model=ChatHistoryResponse)
def my_chats(
    request: Request,
    user_id: int = Depends(require_api_user_id),
    backend: ChatBackend = Depends(get_chat_backend),
) -> ChatHistoryResponse:
    try:
        turns = backend.history(user_id=user_id, limit=50)[:50]
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="대화 기록을 불러오지 못했어요.",
        ) from None

    return ChatHistoryResponse(
        items=[
            ChatRecordResponse(
                id=turn.id,
                question=turn.question,
                answer=turn.answer,
                created_at=turn.created_at,
                status=turn.status,
                error_code=turn.error_code,
            )
            for turn in turns
        ]
    )
