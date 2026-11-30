"""SQLite persistence layer with constraints, transactions, and guaranteed cleanup."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from src.config import ensure_parent_dir
from src.exceptions import DatabaseError
from src.models import BookRecord, StoredBookRecord, StoredUserRecord, UserRecord, utc_now_iso

logger = logging.getLogger(__name__)

_BOOKS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_key TEXT NOT NULL UNIQUE CHECK(length(trim(book_key)) > 0),
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    author TEXT,
    publication_year INTEGER CHECK(publication_year IS NULL OR publication_year >= 1000),
    source_url TEXT NOT NULL CHECK(length(trim(source_url)) > 0),
    retrieved_at TEXT NOT NULL CHECK(length(trim(retrieved_at)) > 0),
    created_at TEXT NOT NULL CHECK(length(trim(created_at)) > 0),
    updated_at TEXT NOT NULL CHECK(length(trim(updated_at)) > 0)
);
"""

_USERS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    email TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK(length(trim(email)) > 0),
    created_at TEXT NOT NULL CHECK(length(trim(created_at)) > 0)
);
"""


class DatabaseManager:
    """Manages SQLite connections, schemas, atomic transactions, and queries."""

    def __init__(self, db_path: Path | str, *, timeout_seconds: float = 5.0) -> None:
        self._db_target = str(db_path)
        self._db_path = Path(self._db_target)
        self._timeout = timeout_seconds

    @property
    def db_path(self) -> Path:
        return self._db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn: sqlite3.Connection | None = None
        try:
            if self._db_target != ":memory:":
                ensure_parent_dir(self._db_path)
            conn = sqlite3.connect(self._db_target, timeout=self._timeout, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
        except (OSError, sqlite3.Error) as exc:
            if conn is not None:
                conn.close()
            raise DatabaseError(f"Failed to connect to SQLite '{self._db_target}': {exc}") from exc

        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self, conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
        """Run database writes inside one atomic transaction with rollback on error."""
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            raise DatabaseError(f"Failed to begin transaction: {exc}") from exc

        try:
            yield conn
            conn.execute("COMMIT")
            logger.info("SQLite transaction committed.")
        except Exception as exc:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                    logger.error("SQLite transaction rolled back: %s", exc)
                except sqlite3.Error as rollback_exc:
                    logger.error("Rollback failed: %s", rollback_exc)
            if isinstance(exc, DatabaseError):
                raise
            raise DatabaseError(f"Database operation failed and was rolled back: {exc}") from exc

    def initialize_schema(self) -> None:
        """Create books and users tables if they do not exist."""
        with self._connect() as conn:
            with self.transaction(conn):
                conn.execute(_BOOKS_SCHEMA_SQL)
                conn.execute(_USERS_SCHEMA_SQL)

    def insert_books(self, books: Sequence[BookRecord]) -> tuple[int, int]:
        """Insert books in one transaction using INSERT OR IGNORE; return (inserted, skipped)."""
        if not books:
            return 0, 0

        inserted = 0
        skipped = 0
        now = utc_now_iso()
        sql = """
            INSERT OR IGNORE INTO books (
                book_key, title, author, publication_year,
                source_url, retrieved_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """

        with self._connect() as conn:
            with self.transaction(conn):
                for book in books:
                    cur = conn.execute(
                        sql,
                        (
                            book.book_key,
                            book.title,
                            book.author,
                            book.publication_year,
                            book.source_url,
                            book.retrieved_at,
                            now,
                            now,
                        ),
                    )
                    if cur.rowcount == 1:
                        inserted += 1
                    else:
                        skipped += 1
        return inserted, skipped

    def fetch_all_books(self) -> list[StoredBookRecord]:
        """Retrieve all books directly from SQLite ordered by id."""
        sql = """
            SELECT id, book_key, title, author, publication_year,
                   source_url, retrieved_at, created_at, updated_at
            FROM books
            ORDER BY id ASC
        """
        with self._connect() as conn:
            try:
                rows = conn.execute(sql).fetchall()
            except sqlite3.Error as exc:
                raise DatabaseError(f"Failed to query books: {exc}") from exc

        return [StoredBookRecord(**dict(row)) for row in rows]

    def insert_users(self, users: Sequence[UserRecord]) -> tuple[int, int]:
        """Insert users in one transaction using INSERT OR IGNORE; return (inserted, skipped)."""
        if not users:
            return 0, 0

        inserted = 0
        skipped = 0
        now = utc_now_iso()
        sql = "INSERT OR IGNORE INTO users (name, email, created_at) VALUES (?, ?, ?)"

        with self._connect() as conn:
            with self.transaction(conn):
                for user in users:
                    cur = conn.execute(sql, (user.name, user.email, now))
                    if cur.rowcount == 1:
                        inserted += 1
                    else:
                        skipped += 1
        return inserted, skipped

    def fetch_all_users(self) -> list[StoredUserRecord]:
        """Retrieve all users directly from SQLite ordered by id."""
        sql = "SELECT id, name, email, created_at FROM users ORDER BY id ASC"
        with self._connect() as conn:
            try:
                rows = conn.execute(sql).fetchall()
            except sqlite3.Error as exc:
                raise DatabaseError(f"Failed to query users: {exc}") from exc

        return [StoredUserRecord(**dict(row)) for row in rows]
