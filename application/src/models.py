"""Immutable data models and pipeline execution summaries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class BookRecord:
    """Validated book record ready for SQLite insertion."""

    book_key: str
    title: str
    author: str | None
    publication_year: int | None
    source_url: str
    retrieved_at: str


@dataclass(frozen=True)
class StoredBookRecord:
    """Book record retrieved directly from the SQLite books table."""

    id: int
    book_key: str
    title: str
    author: str | None
    publication_year: int | None
    source_url: str
    retrieved_at: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class StudentScoreRecord:
    """Validated student score record."""

    name: str
    score: float


@dataclass(frozen=True)
class UserRecord:
    """Validated user record parsed from CSV."""

    name: str
    email: str


@dataclass(frozen=True)
class StoredUserRecord:
    """User record retrieved directly from the SQLite users table."""

    id: int
    name: str
    email: str
    created_at: str


@dataclass(frozen=True)
class BookPipelineSummary:
    """Execution summary for the book ingestion pipeline."""

    api_records_fetched: int
    valid_records: int
    invalid_records: int
    new_records_inserted: int
    duplicates_skipped: int
    records_retrieved_from_db: int
    status: str
    error_message: str | None = None


@dataclass(frozen=True)
class ScorePipelineSummary:
    """Execution summary for the student score pipeline."""

    total_records_fetched: int
    valid_records: int
    rejected_records: int
    average_score: float | None
    chart_output_path: Path | None
    status: str
    message: str | None = None


@dataclass(frozen=True)
class UserCsvPipelineSummary:
    """Execution summary for the CSV user ingestion pipeline."""

    total_csv_rows_read: int
    valid_rows: int
    invalid_rows: int
    inserted_rows: int
    duplicate_rows_skipped: int
    status: str
    error_message: str | None = None
