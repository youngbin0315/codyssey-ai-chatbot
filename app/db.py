from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
import sqlite3


@contextmanager
def connect_db(path: Path) -> Iterator[sqlite3.Connection]:
    """Open one connection and commit or roll back its transaction."""
    with closing(sqlite3.connect(path, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection


def _create_tables(connection: sqlite3.Connection, *, suffix: str = "") -> None:
    # suffix는 이 모듈의 고정 문자열만 사용한다. 데이터 값은 항상 파라미터로 바인딩한다.
    connection.execute(f"""
            CREATE TABLE IF NOT EXISTS users{suffix} (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
    """)
    _create_chat_table(connection, suffix=suffix)


def _create_chat_table(connection: sqlite3.Connection, *, suffix: str = "") -> None:
    connection.execute(f"""
            CREATE TABLE IF NOT EXISTS chat_logs{suffix} (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                question TEXT NOT NULL,
                answer TEXT,
                created_at DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                status TEXT NOT NULL DEFAULT 'completed'
                    CHECK (status IN ('pending', 'completed', 'failed')),
                error_code TEXT,
                CHECK (
                    (status = 'pending' AND answer IS NULL AND error_code IS NULL) OR
                    (status = 'completed' AND answer IS NOT NULL AND length(trim(answer)) > 0 AND error_code IS NULL) OR
                    (status = 'failed' AND answer IS NULL AND error_code IS NOT NULL)
                )
            )
    """)


def _migrate_created_at(connection: sqlite3.Connection) -> None:
    """Rebuild legacy TEXT columns without losing users, chat IDs or timestamps."""
    columns = {
        table: {row["name"]: row["type"].upper() for row in connection.execute(f"PRAGMA table_info({table})")}
        for table in ("users", "chat_logs")
    }
    if all(columns[table]["created_at"] == "DATETIME" for table in columns):
        return

    # 시작 시 확보한 쓰기 잠금 안에서 두 테이블을 함께 변환한다.
    _create_tables(connection, suffix="_datetime_migration")
    for table, fields in (
        ("users", "id, username, password_hash, created_at"),
        ("chat_logs", "id, user_id, question, answer, created_at"),
    ):
        if table == "chat_logs" and "status" in columns[table]:
            fields += ", status, error_code"
        connection.execute(
            f"INSERT INTO {table}_datetime_migration ({fields}) SELECT {fields} FROM {table}"
        )
        # 기존 문자열을 날짜로 검증하고, 소수점 정밀도를 유지하며 UTC로 통일한다.
        for row in connection.execute(f"SELECT id, created_at FROM {table}"):
            try:
                value = datetime.fromisoformat(row["created_at"])
                if value.tzinfo is None:
                    value = value.replace(tzinfo=UTC)
                timestamp = value.astimezone(UTC).isoformat().replace("+00:00", "Z")
            except (ValueError, TypeError, OverflowError):
                raise RuntimeError(f"Invalid created_at in {table}; migration rolled back.") from None
            connection.execute(
                f"UPDATE {table}_datetime_migration SET created_at = ? WHERE id = ?",
                (timestamp, row["id"]),
            )

    connection.execute("DROP TABLE chat_logs")
    connection.execute("DROP TABLE users")
    connection.execute("ALTER TABLE users_datetime_migration RENAME TO users")
    connection.execute("ALTER TABLE chat_logs_datetime_migration RENAME TO chat_logs")


def _migrate_chat_status(connection: sqlite3.Connection) -> None:
    """Keep old successful pairs as completed and allow unanswered questions."""
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(chat_logs)")}
    if "status" in columns:
        return
    _create_chat_table(connection, suffix="_status_migration")
    connection.execute("""
        INSERT INTO chat_logs_status_migration (id, user_id, question, answer, created_at)
        SELECT id, user_id, question, answer, created_at FROM chat_logs
    """)
    connection.execute("DROP TABLE chat_logs")
    connection.execute("ALTER TABLE chat_logs_status_migration RENAME TO chat_logs")


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        # 부모 테이블 재생성을 위해 이 초기화 연결에서만 외래 키 검사를 잠시 중단한다.
        # 커밋 전 무결성을 검증하며, 일반 DB 연결에서는 항상 외래 키 검사를 켠다.
        connection.execute("PRAGMA foreign_keys = OFF")
        try:
            connection.execute("BEGIN IMMEDIATE")
            _create_tables(connection)
            _migrate_created_at(connection)
            _migrate_chat_status(connection)
            connection.execute("CREATE INDEX IF NOT EXISTS chat_logs_user_id_id ON chat_logs(user_id, id)")
            connection.execute("CREATE INDEX IF NOT EXISTS chat_logs_user_status_id ON chat_logs(user_id, status, id)")
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RuntimeError("Database foreign key check failed; migration rolled back.")
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.execute("PRAGMA foreign_keys = ON")
