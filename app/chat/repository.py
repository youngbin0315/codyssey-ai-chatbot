import sqlite3
from datetime import UTC
from pathlib import Path

from sqlalchemy import create_engine, event, select, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.chat.exceptions import ChatError, SAFE_FAILURE_CODES
from app.chat.sqlite_models import ChatLogRow
from app.chat.types import ChatStatus, ChatTurn


# SQLite는 연결마다 외래 키 검사를 켜야 한다. 없는 사용자의 ID로 기록을 저장하는 것을 막는다.
def _enable_foreign_keys(connection: sqlite3.Connection, _record: object) -> None:
    connection.execute("PRAGMA foreign_keys = ON").close()


# ORM으로 읽은 행을 일반 데이터 객체로 바꾼다. 웹 화면과 서비스는 SQLAlchemy 객체를 받지 않는다.
def _to_turn(row: ChatLogRow) -> ChatTurn:
    # SQLite에는 시간대 전용 저장 타입이 없다. DB의 UTC 시각을 시간대 있는 datetime으로 반환한다.
    created_at = row.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return ChatTurn(row.id, row.question, row.answer, created_at.astimezone(UTC), row.status, row.error_code)


class ChatRepository:
    def __init__(self, path: Path) -> None:
        # 기존 SQLite 파일에 연결한다. 세션을 닫으면 연결도 닫고, DB 오류 메시지의 SQL 인자는 숨긴다.
        self.engine = create_engine(
            URL.create("sqlite+pysqlite", database=str(path)),
            connect_args={"timeout": 5},
            poolclass=NullPool,
            hide_parameters=True,
        )
        event.listen(self.engine, "connect", _enable_foreign_keys)

    def history(self, *, user_id: int, limit: int, completed_only: bool = False) -> list[ChatTurn]:
        # 로그인한 사용자 ID로 범위를 제한하고 최신 기록부터 지정한 수만큼 조회한다.
        query = (
            select(ChatLogRow)
            .where(ChatLogRow.user_id == user_id)
            .order_by(ChatLogRow.id.desc())
            .limit(limit)
        )
        if completed_only:
            # LIMIT보다 먼저 완료 상태를 걸러 실패 기록이 문맥 개수를 차지하지 않게 한다.
            query = query.where(ChatLogRow.status == ChatStatus.COMPLETED)
        try:
            with Session(self.engine) as session:
                return [_to_turn(row) for row in session.scalars(query)]
        # DB 라이브러리의 오류를 공용 채팅 오류로 바꾼다. 화면은 안전한 안내만 받는다.
        except SQLAlchemyError as error:
            raise ChatError("DB_READ_FAILURE", "대화 기록을 불러오지 못했어요.", 500) from error

    def save(self, *, user_id: int, question: str, answer: str) -> ChatTurn:
        """Import an already completed pair; new requests start with create_pending."""
        return self._insert(user_id=user_id, question=question, answer=answer, status=ChatStatus.COMPLETED)

    def create_pending(self, *, user_id: int, question: str) -> ChatTurn:
        return self._insert(user_id=user_id, question=question, answer=None, status=ChatStatus.PENDING)

    def _insert(self, *, user_id: int, question: str, answer: str | None, status: ChatStatus) -> ChatTurn:
        try:
            with Session(self.engine) as session, session.begin():
                row = ChatLogRow(user_id=user_id, question=question, answer=answer, status=status)
                session.add(row)
                # INSERT를 DB에 보내 생성된 ID와 저장 시각을 확보한다. 커밋은 블록을 나갈 때 이루어진다.
                session.flush()
                return _to_turn(row)
        except SQLAlchemyError as error:
            raise ChatError(
                "DB_SAVE_FAILURE", "대화를 저장하지 못했어요. 다시 시도해 주세요.", 500
            ) from error

    def complete(self, *, user_id: int, chat_id: int, answer: str) -> ChatTurn:
        return self._finish(user_id=user_id, chat_id=chat_id, status=ChatStatus.COMPLETED,
                            answer=answer, error_code=None)

    def fail(self, *, user_id: int, chat_id: int, error_code: str) -> ChatTurn:
        # 외부 오류 본문이나 임의 문자열은 저장하지 않는다.
        safe_code = error_code if error_code in SAFE_FAILURE_CODES else "INTERNAL_FAILURE"
        return self._finish(user_id=user_id, chat_id=chat_id, status=ChatStatus.FAILED,
                            answer=None, error_code=safe_code)

    def _finish(self, *, user_id: int, chat_id: int, status: ChatStatus,
                answer: str | None, error_code: str | None) -> ChatTurn:
        # 사용자와 pending 상태를 UPDATE 조건에 함께 넣어 타인 기록·완료 기록의 덮어쓰기를 막는다.
        statement = (
            update(ChatLogRow)
            .where(ChatLogRow.id == chat_id, ChatLogRow.user_id == user_id,
                   ChatLogRow.status == ChatStatus.PENDING)
            .values(status=status, answer=answer, error_code=error_code)
            .returning(ChatLogRow)
        )
        try:
            with Session(self.engine) as session, session.begin():
                row = session.scalars(statement).one_or_none()
                if row is None:
                    raise ChatError("DB_SAVE_FAILURE", "대화 상태를 변경하지 못했어요.", 500)
                return _to_turn(row)
        except SQLAlchemyError as error:
            raise ChatError("DB_SAVE_FAILURE", "대화 상태를 저장하지 못했어요.", 500) from error
