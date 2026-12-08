from pathlib import Path

from app.chat.contracts import ChatTurn
from app.db import connect_db


class ChatRepository:
    def __init__(self, path: Path) -> None:
        self.path = path

    def history(self, *, user_id: int, limit: int) -> list[ChatTurn]:
        with connect_db(self.path) as connection:
            rows = connection.execute(
                """
                SELECT id, question, answer, created_at
                FROM chat_logs
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [ChatTurn(**dict(row)) for row in rows]

    def save(self, *, user_id: int, question: str, answer: str) -> ChatTurn:
        with connect_db(self.path) as connection:
            row = connection.execute(
                """
                INSERT INTO chat_logs (user_id, question, answer)
                VALUES (?, ?, ?)
                RETURNING id, question, answer, created_at
                """,
                (user_id, question, answer),
            ).fetchone()
        return ChatTurn(**dict(row))
