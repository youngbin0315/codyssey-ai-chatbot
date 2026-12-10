from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.chat.wiring import build_chat_backend
from app.config import Settings, settings
from app.db import init_db
from app.web.routes.auth import router as auth_router
from app.web.routes.chat import router as chat_router
from app.web.routes.chat_history import router as chat_history_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app_settings = app.state.settings
    if app_settings.session_secret is None or not app_settings.session_secret.get_secret_value().strip():
        raise RuntimeError("SESSION_SECRET must be set before starting the app.")
    init_db(app_settings.database_path)
    app.state.chat_backend = build_chat_backend(app_settings)
    yield


def create_app(app_settings: Settings = settings) -> FastAPI:
    app = FastAPI(title="Codyssey AI Chatbot", lifespan=lifespan)
    app.state.settings = app_settings
    secret = (
        app_settings.session_secret.get_secret_value()
        if app_settings.session_secret and app_settings.session_secret.get_secret_value().strip()
        else "SESSION_SECRET-not-configured"
    )
    app.add_middleware(
        SessionMiddleware,
        secret_key=secret,
        same_site="lax",
        https_only=app_settings.session_cookie_secure,
    )
    app.mount(
        "/static",
        StaticFiles(directory=Path(__file__).parent / "web" / "static"),
        name="static",
    )
    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(chat_history_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
