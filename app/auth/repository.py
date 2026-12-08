import sqlite3
from pathlib import Path

from app.db import connect_db


def create_user(database_path: Path, username: str, password_hash: str) -> int:
    with connect_db(database_path) as connection:
        cursor = connection.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash),
        )
        return int(cursor.lastrowid)


def get_user_by_username(database_path: Path, username: str) -> dict[str, int | str] | None:
    with connect_db(database_path) as connection:
        row = connection.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    return dict(row) if row is not None else None


def is_duplicate_username_error(error: sqlite3.IntegrityError) -> bool:
    return "UNIQUE constraint failed: users.username" in str(error)
