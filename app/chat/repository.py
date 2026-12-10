import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.chat.errors import ChatError
from app.chat.sqlite_models import ChatLogRow
from app.chat.types import ChatTurn


def _enable_foreign_keys(connection: sqlite3.Connection, _record: object) -> None:
    connection.execute("PRAGMA foreign_keys = ON").close()


def _to_turn(row: ChatLogRow) -> ChatTurn:
    return ChatTurn(row.id, row.question, row.answer, row.created_at)


class ChatRepository:
    def __init__(self, path: Path) -> None:
        self.engine = create_engine(
            URL.create("sqlite+pysqlite", database=str(path)),
            connect_args={"timeout": 5},
            poolclass=NullPool,
            hide_parameters=True,
        )
        event.listen(self.engine, "connect", _enable_foreign_keys)

    def history(self, *, user_id: int, limit: int) -> list[ChatTurn]:
        query = (
            select(ChatLogRow)
            .where(ChatLogRow.user_id == user_id)
            .order_by(ChatLogRow.id.desc())
            .limit(limit)
        )
        try:
            with Session(self.engine) as session:
                return [_to_turn(row) for row in session.scalars(query)]
        except SQLAlchemyError as error:
            raise ChatError("DB_READ_FAILURE", "대화 기록을 불러오지 못했어요.", 500) from error

    def save(self, *, user_id: int, question: str, answer: str) -> ChatTurn:
        try:
            with Session(self.engine) as session, session.begin():
                row = ChatLogRow(user_id=user_id, question=question, answer=answer)
                session.add(row)
                session.flush()
                return _to_turn(row)
        except SQLAlchemyError as error:
            raise ChatError(
                "DB_SAVE_FAILURE", "대화를 저장하지 못했어요. 다시 시도해 주세요.", 500
            ) from error
