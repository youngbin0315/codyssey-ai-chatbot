from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from app.chat.contracts import ChatBackend
from app.chat.wiring import get_chat_backend


router = APIRouter()


class ChatRecordResponse(BaseModel):
    id: int
    question: str
    answer: str
    created_at: str


class ChatHistoryResponse(BaseModel):
    items: list[ChatRecordResponse]


@router.get("/api/me/chats", response_model=ChatHistoryResponse)
def my_chats(
    request: Request,
    backend: ChatBackend = Depends(get_chat_backend),
) -> ChatHistoryResponse:
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="로그인이 필요해요.",
        )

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
            )
            for turn in turns
        ]
    )
