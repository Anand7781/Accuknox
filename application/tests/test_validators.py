"""Tests for API envelope, book, score, and CSV validation/normalization."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.exceptions import ApiResponseError, CsvError, ValidationError
from src.validators import (
    normalize_authors,
    normalize_work_key,
    parse_book_record,
    parse_publication_year,
    parse_score_record,
    parse_user_row,
    read_users_csv,
    validate_book_api_response,
    validate_score_api_response,
)


def test_api_envelope_validators() -> None:
    assert len(validate_book_api_response({"docs": [{"key": "/works/OL1W", "title": "A"}]})) == 1
    assert len(validate_score_api_response({"students": [{"name": "Ada", "score": 95}]})) == 1

    for bad in ([], {}, {"docs": "nope"}, {"docs": ["not-a-dict"]}):
        with pytest.raises(ApiResponseError):
            validate_book_api_response(bad)


@pytest.mark.parametrize(
    "raw,expected",
    [("/works/OL27448W", "OL27448W"), ("works/OL27448W/", "OL27448W"), (" OL27448W ", "OL27448W")],
)
def test_normalize_work_key(raw: str, expected: str) -> None:
    assert normalize_work_key(raw) == expected


@pytest.mark.parametrize("bad", ["", " ", "/works/", "/works", "works", None, 123, "/books/OL1M"])
def test_normalize_work_key_rejects_invalid(bad: object) -> None:
    with pytest.raises(ValidationError):
        normalize_work_key(bad)


def test_normalize_authors_and_publication_year() -> None:
    assert normalize_authors(["  Frank Herbert ", None, 123, " ", "Brian Herbert"]) == "Frank Herbert, Brian Herbert"
    assert normalize_authors("  Ada Lovelace ") == "Ada Lovelace"
    assert normalize_authors(None) is None
    assert parse_publication_year(1984) == 1984
    assert parse_publication_year("2020") == 2020
    assert parse_publication_year(None) is None

    for bad in [True, 2020.5, "abc", 999, datetime.now(UTC).year + 5]:
        with pytest.raises(ValidationError):
            parse_publication_year(bad)


def test_parse_book_record_valid_and_invalid() -> None:
    book, reason = parse_book_record(
        {"key": "/works/OL1W", "title": "  Dune  ", "author_name": ["Frank Herbert"], "first_publish_year": 1965},
        source_url="https://openlibrary.org/search.json",
        retrieved_at="2026-11-28T00:00:00+00:00",
    )
    assert reason is None
    assert book is not None
    assert book.book_key == "OL1W"
    assert book.title == "Dune"

    for bad in (
        {"key": "/works/OL1W"},
        {"key": "/works/OL1W", "title": "   "},
        {"title": "No Key"},
        {"key": "/works/OL1W", "title": "Bad Year", "first_publish_year": "nope"},
    ):
        rec, err = parse_book_record(bad, source_url="https://x", retrieved_at="2026")
        assert rec is None
        assert err is not None


def test_parse_score_record_valid_and_invalid() -> None:
    rec, err = parse_score_record({"name": " Ada ", "score": 100})
    assert err is None
    assert rec is not None and rec.score == 100.0

    for bad in (
        {"name": "", "score": 50},
        {"name": "Ada"},
        {"name": "Ada", "score": "90"},
        {"name": "Ada", "score": True},
        {"name": "Ada", "score": -1},
        {"name": "Ada", "score": 101},
    ):
        parsed, reason = parse_score_record(bad)
        assert parsed is None and reason is not None


def test_csv_header_and_row_validation(tmp_path: Path) -> None:
    csv_file = tmp_path / "users.csv"
    csv_file.write_text("name, email\nAlice, Alice@Example.COM\n", encoding="utf-8")
    rows = read_users_csv(csv_file)
    assert len(rows) == 1
    user, err = parse_user_row(rows[0][1])
    assert err is None
    assert user is not None and user.email == "alice@example.com"

    with pytest.raises(CsvError):
        read_users_csv(tmp_path / "missing.csv")

    bad_headers = tmp_path / "bad.csv"
    bad_headers.write_text("user,mail\nAlice,a@b.com\n", encoding="utf-8")
    with pytest.raises(CsvError):
        read_users_csv(bad_headers)

    for bad_row in (
        {"name": "", "email": "a@b.com"},
        {"name": "Alice", "email": "not-an-email"},
        {"name": "Alice", "email": None},
        {"name": "Alice", "email": "a@b.com", None: ["extra"]},
    ):
        u, reason = parse_user_row(bad_row)
        assert u is None and reason is not None
