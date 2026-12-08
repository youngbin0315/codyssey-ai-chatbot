from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.auth.dependencies import require_session_user_id
from app.auth.security import csrf_token_for
from app.chat.contracts import ChatBackend, ChatError
from app.chat.wiring import get_chat_backend


router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")


@router.get("/chat", response_class=HTMLResponse)
def chat_page(
    request: Request,
    user_id: int = Depends(require_session_user_id),
    backend: ChatBackend = Depends(get_chat_backend),
) -> HTMLResponse:
    try:
        turns = list(reversed(backend.history(user_id=user_id, limit=50)))
        error = None
        status_code = 200
    except ChatError as chat_error:
        turns = []
        error = chat_error.message
        status_code = chat_error.status_code

    return templates.TemplateResponse(
        request=request,
        name="chat.html",
        context={
            "csrf_token": csrf_token_for(request),
            "turns": turns,
            "error": error,
        },
        status_code=status_code,
    )
