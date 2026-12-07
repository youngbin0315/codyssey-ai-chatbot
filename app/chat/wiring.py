from fastapi import HTTPException, Request

from app.chat.contracts import ChatBackend


def get_chat_backend(request: Request) -> ChatBackend:
    """Provide an injection point for SSR routes and their tests."""
    backend = getattr(request.app.state, "chat_backend", None)
    if backend is None:
        raise HTTPException(status_code=503, detail="Chat backend is not configured.")
    return backend
