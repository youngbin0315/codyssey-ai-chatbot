from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_path: Path = Path("data/chat.sqlite3")
    session_secret: SecretStr | None = None
    session_cookie_secure: bool = False
    ai_api_key: SecretStr | None = None
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = ""
    ai_timeout_seconds: float = Field(default=25, gt=0, le=120)
    chat_history_turns: int = Field(default=3, ge=1, le=20)


settings = Settings()
