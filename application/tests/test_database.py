"""Tests for SQLite DatabaseManager schema, constraints, transactions, and rollbacks."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.database import DatabaseManager
from src.exceptions import DatabaseError
from src.models import BookRecord, UserRecord


def test_schema_and_empty_retrieval(db_manager: DatabaseManager) -> None:
    db_manager.initialize_schema()
    assert db_manager.fetch_all_books() == []
    assert db_manager.fetch_all_users() == []


def test_insert_books_is_idempotent_and_preserves_existing(db_manager: DatabaseManager) -> None:
    db_manager.initialize_schema()
    b1 = BookRecord("OL1W", "Original", "Author A", 2001, "https://openlibrary.org/search.json", "2026")
    b1_dup = BookRecord("OL1W", "Updated", "Author B", 2020, "https://openlibrary.org/search.json", "2026")
    b2 = BookRecord("OL2W", "Second", None, None, "https://openlibrary.org/search.json", "2026")

    assert db_manager.insert_books([b1]) == (1, 0)
    assert db_manager.insert_books([b1_dup, b2]) == (1, 1)

    stored = db_manager.fetch_all_books()
    assert [b.title for b in stored] == ["Original", "Second"]


def test_transaction_rolls_back_completely_on_mid_batch_failure(db_manager: DatabaseManager) -> None:
    db_manager.initialize_schema()
    with sqlite3.connect(db_manager.db_path) as conn:
        conn.execute(
            """
            CREATE TRIGGER abort_second
            BEFORE INSERT ON books
            WHEN NEW.book_key = 'OL_FAIL'
            BEGIN
                SELECT RAISE(ABORT, 'simulated failure');
            END;
            """
        )

    batch = [
        BookRecord("OL_OK", "Valid", "Author", 2020, "https://x", "2026"),
        BookRecord("OL_FAIL", "Fails", "Author", 2021, "https://x", "2026"),
    ]
    with pytest.raises(DatabaseError):
        db_manager.insert_books(batch)

    assert db_manager.fetch_all_books() == []


def test_constraints_and_sql_injection_safety(db_manager: DatabaseManager) -> None:
    db_manager.initialize_schema()
    malicious = BookRecord("OL99W", "'; DROP TABLE books; --", "O'Reilly", 2023, "https://x", "2026")
    assert db_manager.insert_books([malicious]) == (1, 0)
    assert db_manager.fetch_all_books()[0].title == "'; DROP TABLE books; --"

    with sqlite3.connect(db_manager.db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO users (name, email, created_at) VALUES ('   ', 'a@b.com', '2026')")


def test_insert_users_case_insensitive_duplicate(db_manager: DatabaseManager) -> None:
    db_manager.initialize_schema()
    assert db_manager.insert_users([UserRecord("Alice", "alice@example.com")]) == (1, 0)
    assert db_manager.insert_users(
        [UserRecord("Alice 2", "ALICE@EXAMPLE.COM"), UserRecord("Bob", "bob@example.com")]
    ) == (1, 1)
    assert [u.email for u in db_manager.fetch_all_users()] == ["alice@example.com", "bob@example.com"]


def test_unwritable_db_path_raises_database_error(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(DatabaseError):
        DatabaseManager(blocker / "db.sqlite").initialize_schema()
