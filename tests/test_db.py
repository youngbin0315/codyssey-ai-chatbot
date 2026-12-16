import sqlite3
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.chat.repository import ChatRepository
from app.db import _migrate_chat_status, _migrate_created_at, connect_db, init_db
from app.chat.schemas import ChatStatus


class DatetimeMigrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "chat.sqlite3"

    def legacy_database(self, *, timestamp="2026-12-07T19:00:00.123456+09:00", user_id=7, datetime_columns=False):
        with sqlite3.connect(self.path) as connection:
            connection.executescript("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                );
                CREATE TABLE chat_logs (
                    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                    question TEXT NOT NULL, answer TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                );
                CREATE INDEX chat_logs_user_id_id ON chat_logs(user_id, id);
            """.replace("created_at TEXT", "created_at DATETIME" if datetime_columns else "created_at TEXT"))
            connection.execute("INSERT INTO users VALUES (?, ?, ?, ?)", (7, "student", "stored-hash", timestamp))
            connection.execute("INSERT INTO chat_logs VALUES (?, ?, ?, ?, ?)", (42, user_id, "질문", "답변", timestamp))

    def assert_datetime_schema(self):
        with connect_db(self.path) as connection:
            for table in ("users", "chat_logs"):
                columns = {row["name"]: row["type"] for row in connection.execute(f"PRAGMA table_info({table})")}
                self.assertEqual(columns["created_at"], "DATETIME")
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            indexes = connection.execute("PRAGMA index_list(chat_logs)").fetchall()
            self.assertIn("chat_logs_user_id_id", [row["name"] for row in indexes])

    def test_new_database_and_repeated_startup(self):
        init_db(self.path)
        init_db(self.path)
        self.assert_datetime_schema()
        with connect_db(self.path) as connection:
            connection.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", ("new", "hash"))
            value = connection.execute("SELECT created_at FROM users").fetchone()[0]
        self.assertEqual(datetime.fromisoformat(value).tzinfo, UTC)
        turn = ChatRepository(self.path).save(user_id=1, question="질문", answer="답변")
        self.assertIsInstance(turn.created_at, datetime)
        self.assertEqual(turn.created_at.tzinfo, UTC)

    def test_migration_preserves_records_precision_constraints_and_new_writes(self):
        self.legacy_database()
        init_db(self.path)
        init_db(self.path)
        self.assert_datetime_schema()
        repository = ChatRepository(self.path)
        old = repository.history(user_id=7, limit=10)[0]
        self.assertEqual((old.id, old.question, old.answer), (42, "질문", "답변"))
        self.assertEqual((old.status, old.error_code), (ChatStatus.COMPLETED, None))
        self.assertEqual(old.created_at, datetime(2026, 12, 7, 10, 0, 0, 123456, tzinfo=UTC))
        with connect_db(self.path) as connection:
            user = connection.execute("SELECT * FROM users WHERE id = ?", (7,)).fetchone()
            self.assertEqual((user["username"], user["password_hash"]), ("student", "stored-hash"))
            self.assertEqual(datetime.fromisoformat(user["created_at"]), old.created_at)
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", ("student", "other"))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO chat_logs (user_id, question, answer) VALUES (?, ?, ?)", (999, "q", "a"))
        new = repository.save(user_id=7, question="후속 질문", answer="후속 답변")
        self.assertGreater(new.id, old.id)

    def test_invalid_timestamp_rolls_back_without_exposing_value(self):
        self.legacy_database(timestamp="private-invalid-date")
        with self.assertRaises(RuntimeError) as error:
            init_db(self.path)
        self.assertNotIn("private-invalid-date", str(error.exception))
        self.assert_legacy_unchanged()

    def test_orphaned_foreign_key_rolls_back(self):
        self.legacy_database(user_id=99)
        with self.assertRaisesRegex(RuntimeError, "foreign key"):
            init_db(self.path)
        self.assert_legacy_unchanged()

    def test_failure_after_table_rebuild_rolls_back_ddl_and_data(self):
        self.legacy_database()

        def fail_after_rebuild(connection):
            _migrate_created_at(connection)
            raise RuntimeError("simulated interruption")

        with patch("app.db._migrate_created_at", side_effect=fail_after_rebuild):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                init_db(self.path)
        self.assert_legacy_unchanged()
        init_db(self.path)
        self.assert_datetime_schema()

    def test_datetime_database_migrates_status_preserves_data_and_supports_pending(self):
        self.legacy_database(datetime_columns=True)
        init_db(self.path)
        repository = ChatRepository(self.path)
        old = repository.history(user_id=7, limit=1)[0]
        self.assertEqual((old.id, old.status, old.answer), (42, ChatStatus.COMPLETED, "답변"))
        pending = repository.create_pending(user_id=7, question="대기 질문")
        failed = repository.create_pending(user_id=7, question="실패 질문")
        repository.fail(user_id=7, chat_id=failed.id, error_code="private-secret")
        init_db(self.path)
        rows = repository.history(user_id=7, limit=50)
        self.assertEqual([row.status for row in rows], [ChatStatus.FAILED, ChatStatus.PENDING, ChatStatus.COMPLETED])
        self.assertEqual(rows[0].error_code, "INTERNAL_FAILURE")
        self.assertEqual(rows[1].id, pending.id)
        self.assert_datetime_schema()

    def test_status_migration_failure_rolls_back_schema_and_rows(self):
        self.legacy_database(datetime_columns=True)
        def fail_after_rebuild(connection):
            _migrate_chat_status(connection)
            raise RuntimeError("simulated interruption")
        with patch("app.db._migrate_chat_status", side_effect=fail_after_rebuild):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                init_db(self.path)
        self.assert_legacy_unchanged(expected_type="DATETIME")
        init_db(self.path)
        self.assertEqual(ChatRepository(self.path).history(user_id=7, limit=1)[0].status, ChatStatus.COMPLETED)

    def test_database_rejects_unknown_status_and_inconsistent_answer(self):
        init_db(self.path)
        with connect_db(self.path) as connection:
            connection.execute("INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)", (7, "student", "hash"))
            for status, answer, code in (
                ("unknown", None, None), ("pending", "answer", None),
                ("completed", None, None), ("completed", "", None),
                ("failed", None, None), ("completed", "answer", "AI_FAILURE"),
            ):
                with self.subTest(status=status, answer=answer, code=code), self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("INSERT INTO chat_logs (user_id, question, answer, status, error_code) VALUES (?, ?, ?, ?, ?)",
                                       (7, "질문", answer, status, code))

    def assert_legacy_unchanged(self, expected_type="TEXT"):
        with sqlite3.connect(self.path) as connection:
            for table in ("users", "chat_logs"):
                columns = {row[1]: row[2] for row in connection.execute(f"PRAGMA table_info({table})")}
                self.assertEqual(columns["created_at"], expected_type)
                self.assertEqual(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE '%datetime_migration%'").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE '%status_migration%'").fetchone()[0], 0)
