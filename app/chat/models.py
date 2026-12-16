from datetime import datetime

from sqlalchemy import DateTime, Enum, FetchedValue, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.chat.schemas import ChatStatus


# 이 패키지의 SQLAlchemy 모델이 공유하는 기반 클래스다.
class Base(DeclarativeBase):
    pass


class ChatLogRow(Base):
    """Map the existing chat_logs table initialized by app.db."""

    # 새 테이블을 만드는 코드가 아니라 app/db.py에서 초기화하는 기존 chat_logs를 ORM으로 읽고 쓰는 매핑이다.
    __tablename__ = "chat_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # app.db owns the schema and defines the foreign key to users.id.
    user_id: Mapped[int]
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ChatStatus] = mapped_column(
        Enum(ChatStatus, values_callable=lambda enum: [value.value for value in enum],
             native_enum=False, validate_strings=True),
        server_default="completed",
    )
    error_code: Mapped[str | None] = mapped_column(Text)
    # 타임스탬프는 SQLite의 기존 기본값이 만든다. FetchedValue는 ORM이 그 값을 읽도록 표시한다.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
