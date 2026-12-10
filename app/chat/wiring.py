from fastapi import HTTPException, Request

from app.chat.ai_client import AIClient
from app.chat.interfaces import ChatBackend
from app.chat.repository import ChatRepository
from app.chat.service import ChatService
from app.config import Settings


def get_chat_backend(request: Request) -> ChatBackend:
    """Provide an injection point for SSR routes and their tests."""
    # 앱 시작 때 app.state에 등록한 채팅 백엔드를 SSR 라우터에 전달한다.
    backend = getattr(request.app.state, "chat_backend", None)
    if backend is None:
        raise HTTPException(status_code=503, detail="Chat backend is not configured.")
    return backend


def build_chat_backend(settings: Settings) -> ChatBackend:
    # 환경 설정에서 키·모델·타임아웃을 읽어 AI 클라이언트를 만든다.
    api_key = settings.ai_api_key.get_secret_value() if settings.ai_api_key else ""
    client = AIClient(
        base_url=settings.ai_base_url,
        api_key=api_key,
        model=settings.ai_model,
        timeout_seconds=settings.ai_timeout_seconds,
    )
    # DB 저장소와 AI 호출 함수를 채팅 서비스에 연결한다. 서비스가 직접 연결 설정을 관리할 필요가 없다.
    return ChatService(
        ChatRepository(settings.database_path),
        client.complete,
        history_turns=settings.chat_history_turns,
    )
