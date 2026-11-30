"""Validation and normalization for API responses, records, and CSV inputs."""

from __future__ import annotations

import csv
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.exceptions import ApiResponseError, CsvError, ValidationError
from src.models import BookRecord, StudentScoreRecord, UserRecord

MIN_PUBLICATION_YEAR = 1000
REQUIRED_CSV_COLUMNS = frozenset({"name", "email"})
_WORK_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
_INTEGER_STR_PATTERN = re.compile(r"^[+-]?\d+$")
_EMAIL_PATTERN = re.compile(
    r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+$"
)


def _validate_list_envelope(payload: Any, *, key: str, api_name: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ApiResponseError(f"{api_name} API response must be a JSON object.")
    if key not in payload:
        raise ApiResponseError(f"{api_name} API response missing required '{key}' field.")
    items = payload[key]
    if not isinstance(items, list):
        raise ApiResponseError(f"{api_name} API '{key}' field must be a list.")
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise ApiResponseError(f"{api_name} API '{key}[{idx}]' must be a JSON object.")
    return items


def validate_book_api_response(payload: Any) -> list[dict[str, Any]]:
    """Validate Open Library Search JSON envelope and return its docs list."""
    return _validate_list_envelope(payload, key="docs", api_name="Book")


def validate_score_api_response(payload: Any) -> list[dict[str, Any]]:
    """Validate Student Score JSON envelope and return its students list."""
    return _validate_list_envelope(payload, key="students", api_name="Score")


def normalize_work_key(raw_key: Any) -> str:
    """Normalize an Open Library work key (e.g. '/works/OL27448W' -> 'OL27448W')."""
    if not isinstance(raw_key, str):
        raise ValidationError("Work key must be a string.")
    cleaned = raw_key.strip()
    if not cleaned:
        raise ValidationError("Work key must not be empty.")
    if cleaned.startswith("/works/"):
        cleaned = cleaned[len("/works/") :]
    elif cleaned.startswith("works/"):
        cleaned = cleaned[len("works/") :]
    elif cleaned.strip("/") == "works":
        raise ValidationError("Work key is missing an identifier.")

    cleaned = cleaned.strip("/")
    if not cleaned or not _WORK_KEY_PATTERN.fullmatch(cleaned):
        raise ValidationError(f"Invalid work key format: '{raw_key}'.")
    return cleaned


def normalize_authors(raw_author: Any) -> str | None:
    """Normalize Open Library author_name (list or string) into ', '-joined string or None."""
    if raw_author is None:
        return None
    if isinstance(raw_author, str):
        trimmed = raw_author.strip()
        return trimmed or None
    if isinstance(raw_author, list):
        valid = [item.strip() for item in raw_author if isinstance(item, str) and item.strip()]
        return ", ".join(valid) if valid else None
    return None


def parse_publication_year(raw_year: Any, *, current_year: int | None = None) -> int | None:
    """Parse optional publication year within [1000, current_year + 1]."""
    if raw_year is None:
        return None
    if isinstance(raw_year, (bool, float)):
        raise ValidationError("Publication year must be an integer.")
    if isinstance(raw_year, int):
        year = raw_year
    elif isinstance(raw_year, str) and _INTEGER_STR_PATTERN.fullmatch(raw_year.strip()):
        year = int(raw_year.strip())
    else:
        raise ValidationError(f"Invalid publication year: '{raw_year}'.")

    max_year = (current_year if current_year is not None else datetime.now(UTC).year) + 1
    if year < MIN_PUBLICATION_YEAR or year > max_year:
        raise ValidationError(f"Publication year {year} out of range [{MIN_PUBLICATION_YEAR}, {max_year}].")
    return year


def parse_book_record(
    record: Any,
    *,
    source_url: str,
    retrieved_at: str,
    current_year: int | None = None,
) -> tuple[BookRecord | None, str | None]:
    """Validate and normalize a book record, returning (BookRecord, None) or (None, reason)."""
    if not isinstance(record, dict):
        return None, "Book record is not a JSON object."

    try:
        book_key = normalize_work_key(record.get("key"))
    except ValidationError as exc:
        return None, str(exc)

    raw_title = record.get("title")
    if not isinstance(raw_title, str) or not raw_title.strip():
        return None, "Title is missing, non-string, or blank."

    try:
        pub_year = parse_publication_year(
            record.get("first_publish_year"),
            current_year=current_year,
        )
    except ValidationError as exc:
        return None, str(exc)

    return (
        BookRecord(
            book_key=book_key,
            title=raw_title.strip(),
            author=normalize_authors(record.get("author_name")),
            publication_year=pub_year,
            source_url=source_url,
            retrieved_at=retrieved_at,
        ),
        None,
    )


def parse_score_record(record: Any) -> tuple[StudentScoreRecord | None, str | None]:
    """Validate and normalize a student score record (name non-blank, score 0..100)."""
    if not isinstance(record, dict):
        return None, "Score record is not a JSON object."

    raw_name = record.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None, "Student name is missing or blank."

    raw_score = record.get("score")
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        return None, "Student score is missing or non-numeric."

    score = float(raw_score)
    if not math.isfinite(score) or score < 0.0 or score > 100.0:
        return None, f"Student score {score} is outside valid range [0, 100]."

    return StudentScoreRecord(name=raw_name.strip(), score=score), None


def is_valid_email(email: str) -> bool:
    """Validate basic email syntax without allowing spaces or consecutive dots."""
    if not email or len(email) > 254 or any(ch.isspace() for ch in email):
        return False
    local, _, domain = email.partition("@")
    if not local or not domain or len(local) > 64:
        return False
    if ".." in local or ".." in domain or local.startswith(".") or local.endswith("."):
        return False
    return bool(_EMAIL_PATTERN.fullmatch(email))


def read_users_csv(csv_path: Path) -> list[tuple[int, dict[Any, Any]]]:
    """Read and validate users CSV headers and return numbered data rows."""
    if not csv_path.exists():
        raise CsvError(f"CSV file does not exist: {csv_path}")
    if not csv_path.is_file():
        raise CsvError(f"CSV path is not a file: {csv_path}")
    if csv_path.stat().st_size == 0:
        raise CsvError(f"CSV file is empty: {csv_path}")

    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or all(not h.strip() for h in reader.fieldnames):
                raise CsvError(f"CSV file is empty or missing headers: {csv_path}")

            # Trim header whitespace consistently so 'name, email' works reliably
            normalized_headers = [h.strip() for h in reader.fieldnames]
            if any(not h for h in normalized_headers):
                raise CsvError(f"CSV file contains blank column header(s): {csv_path}")
            if len(normalized_headers) != len(set(normalized_headers)):
                raise CsvError(f"CSV file contains duplicate column headers: {csv_path}")

            missing = sorted(REQUIRED_CSV_COLUMNS - set(normalized_headers))
            if missing:
                raise CsvError(f"CSV missing required column(s): {', '.join(missing)}")

            reader.fieldnames = normalized_headers
            rows = [(idx, dict(row)) for idx, row in enumerate(reader, start=1)]
    except CsvError:
        raise
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise CsvError(f"Failed to read CSV file '{csv_path}': {exc}") from exc

    if not rows:
        raise CsvError(f"CSV file contains headers but no data rows: {csv_path}")
    return rows


def parse_user_row(row: Any) -> tuple[UserRecord | None, str | None]:
    """Validate and normalize a CSV user row into a UserRecord."""
    if not isinstance(row, dict):
        return None, "Malformed CSV row."
    if None in row or row.get("name") is None or row.get("email") is None:
        return None, "Malformed CSV row: column count mismatch."

    name = str(row["name"]).strip()
    if not name:
        return None, "User name is empty."

    email = str(row["email"]).strip().lower()
    if not is_valid_email(email):
        return None, "Invalid email format."

    return UserRecord(name=name, email=email), None
