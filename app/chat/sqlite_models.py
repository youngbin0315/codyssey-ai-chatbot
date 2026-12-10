from sqlalchemy import FetchedValue, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ChatLogRow(Base):
    """Map the existing chat_logs table initialized by app.db."""

    __tablename__ = "chat_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # app.db owns the schema and defines the foreign key to users.id.
    user_id: Mapped[int]
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
