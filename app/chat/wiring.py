from fastapi import HTTPException, Request

from app.chat.contracts import ChatBackend
from app.chat.provider import AIProvider
from app.chat.repository import ChatRepository
from app.chat.service import ChatService
from app.config import Settings


def get_chat_backend(request: Request) -> ChatBackend:
    """Provide an injection point for SSR routes and their tests."""
    backend = getattr(request.app.state, "chat_backend", None)
    if backend is None:
        raise HTTPException(status_code=503, detail="Chat backend is not configured.")
    return backend


def build_chat_backend(settings: Settings) -> ChatBackend:
    api_key = settings.ai_api_key.get_secret_value() if settings.ai_api_key else ""
    provider = AIProvider(
        base_url=settings.ai_base_url,
        api_key=api_key,
        model=settings.ai_model,
        timeout_seconds=settings.ai_timeout_seconds,
    )
    return ChatService(
        ChatRepository(settings.database_path),
        provider.complete,
        history_turns=settings.chat_history_turns,
    )
