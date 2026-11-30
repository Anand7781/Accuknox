"""Tests for the CSV user ingestion pipeline and CLI."""

from __future__ import annotations

import io
import sqlite3
from pathlib import Path

import pytest

from src.config import load_config
from src.database import DatabaseManager
from src.main import main
from src.models import UserRecord
from src.pipelines import run_user_csv_pipeline


def test_csv_pipeline_valid_invalid_and_duplicates(tmp_path: Path, tmp_db_path: Path) -> None:
    csv_path = tmp_path / "users.csv"
    csv_path.write_text(
        "\n".join(
            [
                "name,email",
                "Alice,alice@example.com",
                ",missing@example.com",
                "BadEmail,not-an-email",
                "DuplicateAlice,ALICE@example.com",
                "Bob,bob@example.com",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    db = DatabaseManager(tmp_db_path)
    db.initialize_schema()
    db.insert_users([UserRecord("Existing Bob", "bob@example.com")])

    cfg = load_config({"users_csv_path": csv_path, "db_path": tmp_db_path}, env={})
    summary, code = run_user_csv_pipeline(cfg, db=db, output_stream=io.StringIO())

    assert code == 0
    assert summary.status == "SUCCESS"
    assert summary.total_csv_rows_read == 5
    assert summary.valid_rows == 3
    assert summary.invalid_rows == 2
    assert summary.inserted_rows == 1
    assert summary.duplicate_rows_skipped == 2
    assert [u.email for u in db.fetch_all_users()] == ["bob@example.com", "alice@example.com"]


@pytest.mark.parametrize("content", ["", "   \n", "name,email\n", "wrong,headers\na,b@c.com\n"])
def test_csv_pipeline_bad_or_empty_files_fail(
    tmp_path: Path, tmp_db_path: Path, content: str
) -> None:
    csv_path = tmp_path / "bad.csv"
    csv_path.write_text(content, encoding="utf-8")
    cfg = load_config({"users_csv_path": csv_path, "db_path": tmp_db_path}, env={})
    summary, code = run_user_csv_pipeline(cfg, output_stream=io.StringIO())
    assert code == 1 and summary.status == "FAILURE"


def test_csv_pipeline_missing_file_and_rollback(tmp_path: Path, tmp_db_path: Path) -> None:
    cfg_missing = load_config({"users_csv_path": tmp_path / "nope.csv", "db_path": tmp_db_path}, env={})
    _, code_missing = run_user_csv_pipeline(cfg_missing, output_stream=io.StringIO())
    assert code_missing == 1

    csv_path = tmp_path / "users.csv"
    csv_path.write_text("name,email\nAlice,alice@example.com\nFail,fail@example.com\n", encoding="utf-8")
    db = DatabaseManager(tmp_db_path)
    db.initialize_schema()
    with sqlite3.connect(tmp_db_path) as conn:
        conn.execute("CREATE TRIGGER abort_fail BEFORE INSERT ON users WHEN NEW.email='fail@example.com' BEGIN SELECT RAISE(ABORT,'err'); END;")

    cfg = load_config({"users_csv_path": csv_path, "db_path": tmp_db_path}, env={})
    summary, code = run_user_csv_pipeline(cfg, db=db, output_stream=io.StringIO())
    assert code == 1 and summary.status == "FAILURE"
    assert db.fetch_all_users() == []


def test_cli_users_integration(tmp_path: Path, tmp_db_path: Path) -> None:
    csv_path = tmp_path / "users.csv"
    csv_path.write_text("name,email\nAda,ada@example.com\n", encoding="utf-8")
    assert main(["users", "--csv-path", str(csv_path), "--db-path", str(tmp_db_path)]) == 0
    assert main(["users", "--csv-path", str(tmp_path / "missing.csv"), "--db-path", str(tmp_db_path)]) != 0
