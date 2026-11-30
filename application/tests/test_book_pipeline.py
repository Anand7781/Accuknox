"""Tests for the Open Library book ingestion pipeline and CLI."""

from __future__ import annotations

import io
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from src.api_client import ApiClient
from src.config import load_config
from src.database import DatabaseManager
from src.main import main
from src.pipelines import run_book_pipeline


def _client(session: MagicMock) -> ApiClient:
    return ApiClient(max_attempts=3, session=session, sleep_fn=lambda _: None)


def test_book_pipeline_handles_valid_invalid_and_in_response_duplicates(
    tmp_db_path: Path, response_factory
) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(
        200,
        json_body={
            "docs": [
                {"key": "/works/OL1W", "title": "  Complete Book ", "author_name": ["A", 1, "B"], "first_publish_year": 2020},
                {"key": "/works/OL2W", "title": "No Author Or Year"},
                {"key": "/works/OL3W", "title": "String Author", "author_name": "Solo"},
                {"key": "/works/OL4W"},
                {"key": "/works/OL5W", "title": "   "},
                {"key": "/works/OL6W", "title": "Bad Year", "first_publish_year": "nope"},
                {"key": "/works/OL1W", "title": "Duplicate In Batch"},
            ]
        },
    )

    cfg = load_config({"db_path": tmp_db_path}, env={})
    out = io.StringIO()
    summary, code = run_book_pipeline(cfg, api_client=_client(session), output_stream=out)

    assert code == 0
    assert summary.status == "SUCCESS"
    assert summary.api_records_fetched == 7
    assert summary.valid_records == 4
    assert summary.invalid_records == 3
    assert summary.new_records_inserted == 3
    assert summary.duplicates_skipped == 1
    assert summary.records_retrieved_from_db == 3
    assert "A, B" in out.getvalue()


def test_book_pipeline_repeated_execution_displays_sqlite_records_not_api(
    tmp_db_path: Path, response_factory
) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(
        200, json_body={"docs": [{"key": "/works/OL10W", "title": "Stored Title"}]}
    )
    cfg = load_config({"db_path": tmp_db_path}, env={})
    run_book_pipeline(cfg, api_client=_client(session), output_stream=io.StringIO())

    session.get.return_value = response_factory(
        200, json_body={"docs": [{"key": "/works/OL10W", "title": "New API Title"}]}
    )
    out2 = io.StringIO()
    summary2, code2 = run_book_pipeline(cfg, api_client=_client(session), output_stream=out2)

    assert code2 == 0
    assert summary2.new_records_inserted == 0
    assert summary2.duplicates_skipped == 1
    assert "Stored Title" in out2.getvalue()
    assert "New API Title" not in out2.getvalue()


def test_book_pipeline_empty_db_and_rollback_on_error(tmp_db_path: Path, response_factory) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(200, json_body={"docs": []})
    cfg = load_config({"db_path": tmp_db_path}, env={})
    out = io.StringIO()
    summary, code = run_book_pipeline(cfg, api_client=_client(session), output_stream=out)
    assert code == 0 and summary.records_retrieved_from_db == 0
    assert "No book records stored in SQLite." in out.getvalue()

    db = DatabaseManager(tmp_db_path)
    with sqlite3.connect(tmp_db_path) as conn:
        conn.execute("CREATE TRIGGER fail_ol2 BEFORE INSERT ON books WHEN NEW.book_key='OL2W' BEGIN SELECT RAISE(ABORT,'err'); END;")

    session.get.return_value = response_factory(
        200, json_body={"docs": [{"key": "/works/OL1W", "title": "One"}, {"key": "/works/OL2W", "title": "Two"}]}
    )
    fail_summary, fail_code = run_book_pipeline(cfg, api_client=_client(session), db=db, output_stream=io.StringIO())
    assert fail_code == 1
    assert fail_summary.status == "FAILURE"
    assert db.fetch_all_books() == []


def test_cli_books_exit_codes(tmp_db_path: Path, response_factory) -> None:
    ok_session = MagicMock(spec=requests.Session)
    ok_session.get.return_value = response_factory(200, json_body={"docs": [{"key": "/works/OL5W", "title": "CLI Book"}]})
    with patch("src.api_client.requests.Session", return_value=ok_session):
        assert main(["books", "--limit", "1", "--db-path", str(tmp_db_path)]) == 0

    fail_session = MagicMock(spec=requests.Session)
    fail_session.get.return_value = response_factory(500)
    with patch("src.api_client.requests.Session", return_value=fail_session):
        with patch("src.api_client.time.sleep", return_value=None):
            assert main(["books", "--db-path", str(tmp_db_path)]) != 0
