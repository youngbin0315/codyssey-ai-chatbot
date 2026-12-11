from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.auth.dependencies import require_session_user_id
from app.auth.security import csrf_token_for, verify_csrf_token
from app.chat.contracts import ChatBackend, ChatError
from app.chat.wiring import get_chat_backend
from app.chat.schemas import ChatHistoryResponse, ChatRecordResponse


router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")
_ERROR_MESSAGES = {
    "INVALID_QUESTION": (422, "질문은 공백을 제외하고 1~2,000자로 입력해 주세요."),
    "AI_UNCONFIGURED": (503, "AI 기능이 아직 설정되지 않았어요."),
    "AI_FAILURE": (502, "답변을 가져오지 못했어요. 잠시 후 다시 시도해 주세요."),
    "AI_TIMEOUT": (504, "응답 시간이 초과됐어요. 다시 시도해 주세요."),
}
_GENERIC_ERROR = "요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요."


def _safe_chat_error(chat_error: ChatError) -> tuple[int, str]:
    if chat_error.code in _ERROR_MESSAGES:
        return _ERROR_MESSAGES[chat_error.code]
    if chat_error.code.startswith("DB_"):
        return 500, _GENERIC_ERROR
    return 500, _GENERIC_ERROR


def _render_chat(
    request: Request,
    *,
    backend: ChatBackend,
    user_id: int,
    status_code: int = 200,
    error: str | None = None,
    question: str = "",
) -> HTMLResponse:
    try:
        turns = list(reversed(backend.history(user_id=user_id, limit=50)))
    except ChatError as history_error:
        turns = []
        if error is None:
            status_code, error = _safe_chat_error(history_error)
    except Exception:
        turns = []
        if error is None:
            status_code, error = 500, _GENERIC_ERROR

    return templates.TemplateResponse(
        request=request,
        name="chat.html",
        context={
            "csrf_token": csrf_token_for(request),
            "turns": turns,
            "error": error,
            "question": question,
        },
        status_code=status_code,
    )


@router.get("/chat", response_class=HTMLResponse)
def chat_page(
    request: Request,
    user_id: int = Depends(require_session_user_id),
    backend: ChatBackend = Depends(get_chat_backend),
) -> HTMLResponse:
    return _render_chat(request, backend=backend, user_id=user_id)


@router.post("/chat", response_class=HTMLResponse)
def submit_question(
    request: Request,
    question: str = Form(default=""),
    csrf_token: str = Form(default=""),
    user_id: int = Depends(require_session_user_id),
    backend: ChatBackend = Depends(get_chat_backend),
) -> Response:
    if not verify_csrf_token(request.session.get("csrf_token"), csrf_token):
        return _render_chat(
            request,
            backend=backend,
            user_id=user_id,
            status_code=403,
            error="요청을 확인할 수 없어요. 페이지를 새로고침해 주세요.",
            question=question,
        )

    try:
        backend.ask(user_id=user_id, question=question, request_id=str(uuid4()))
    except ChatError as chat_error:
        status_code, error = _safe_chat_error(chat_error)
        return _render_chat(
            request,
            backend=backend,
            user_id=user_id,
            status_code=status_code,
            error=error,
            question=question,
        )
    except Exception:
        return _render_chat(
            request,
            backend=backend,
            user_id=user_id,
            status_code=500,
            error=_GENERIC_ERROR,
            question=question,
        )
    return RedirectResponse("/chat", status_code=303)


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
