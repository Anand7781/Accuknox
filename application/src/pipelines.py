"""Pipeline orchestration for books, student scores, and CSV users."""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from src.api_client import ApiClient
from src.config import AppConfig, ensure_parent_dir
from src.database import DatabaseManager
from src.exceptions import PipelineError
from src.models import (
    BookPipelineSummary,
    BookRecord,
    ScorePipelineSummary,
    StoredBookRecord,
    StudentScoreRecord,
    UserCsvPipelineSummary,
    UserRecord,
    utc_now_iso,
)
from src.validators import (
    parse_book_record,
    parse_score_record,
    parse_user_row,
    read_users_csv,
    validate_book_api_response,
    validate_score_api_response,
)

logger = logging.getLogger(__name__)


def _emit(stream: TextIO, line: str) -> None:
    stream.write(f"{line}\n")


def _print_books(records: Sequence[StoredBookRecord], stream: TextIO) -> None:
    _emit(stream, "\nBooks retrieved from SQLite")
    _emit(stream, "---------------------------")
    if not records:
        _emit(stream, "No book records stored in SQLite.")
        return
    for rec in records:
        author = rec.author if rec.author is not None else "NULL"
        year = str(rec.publication_year) if rec.publication_year is not None else "NULL"
        _emit(stream, f"[{rec.id}] key={rec.book_key} | title={rec.title} | author={author} | year={year}")


def _print_book_summary(s: BookPipelineSummary, stream: TextIO) -> None:
    _emit(stream, "\nPipeline execution summary")
    _emit(stream, "--------------------------")
    _emit(stream, f"API records fetched:       {s.api_records_fetched}")
    _emit(stream, f"Valid records:             {s.valid_records}")
    _emit(stream, f"Invalid records:           {s.invalid_records}")
    _emit(stream, f"New records inserted:      {s.new_records_inserted}")
    _emit(stream, f"Duplicates skipped:        {s.duplicates_skipped}")
    _emit(stream, f"Records retrieved from DB: {s.records_retrieved_from_db}")
    _emit(stream, f"Status:                    {s.status}")
    if s.error_message:
        _emit(stream, f"Error:                     {s.error_message}")


def _print_score_summary(s: ScorePipelineSummary, stream: TextIO) -> None:
    avg = f"{s.average_score:.2f}" if s.average_score is not None else "N/A"
    chart = str(s.chart_output_path) if s.chart_output_path else "Not generated"
    _emit(stream, "\nScore pipeline summary")
    _emit(stream, "----------------------")
    if s.message:
        _emit(stream, f"Message:               {s.message}")
    _emit(stream, f"Total records fetched: {s.total_records_fetched}")
    _emit(stream, f"Valid records:         {s.valid_records}")
    _emit(stream, f"Rejected records:      {s.rejected_records}")
    _emit(stream, f"Average score:         {avg}")
    _emit(stream, f"Chart output path:     {chart}")
    _emit(stream, f"Final status:          {s.status}")


def _print_user_summary(s: UserCsvPipelineSummary, stream: TextIO) -> None:
    _emit(stream, "\nCSV user ingestion summary")
    _emit(stream, "--------------------------")
    _emit(stream, f"Total CSV rows read:    {s.total_csv_rows_read}")
    _emit(stream, f"Valid rows:             {s.valid_rows}")
    _emit(stream, f"Invalid rows:           {s.invalid_rows}")
    _emit(stream, f"Inserted rows:          {s.inserted_rows}")
    _emit(stream, f"Duplicate rows skipped: {s.duplicate_rows_skipped}")
    _emit(stream, f"Final status:           {s.status}")
    if s.error_message:
        _emit(stream, f"Error:                  {s.error_message}")


def _generate_score_chart(
    records: Sequence[StudentScoreRecord],
    average_score: float,
    output_path: Path,
) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    try:
        ensure_parent_dir(output_path)
    except OSError as exc:
        raise PipelineError(f"Cannot create chart output directory '{output_path}': {exc}") from exc

    x_positions = list(range(len(records)))
    names = [rec.name for rec in records]
    scores = [rec.score for rec in records]

    fig, ax = plt.subplots(figsize=(max(8.0, len(records) * 0.9), 5.5))
    try:
        bars = ax.bar(x_positions, scores, color="#2B6CB0", edgecolor="#1A365D", width=0.6)
        ax.axhline(
            average_score,
            color="#C53030",
            linestyle="--",
            linewidth=1.5,
            label=f"Average ({average_score:.2f})",
        )
        ax.set_title("Student Test Scores", fontsize=14, fontweight="bold", pad=12)
        ax.set_xlabel("Student", fontsize=11)
        ax.set_ylabel("Score (0-100)", fontsize=11)
        ax.set_xticks(x_positions)
        ax.set_xticklabels(names, rotation=30 if len(names) > 5 else 0, ha="right" if len(names) > 5 else "center")
        ax.set_ylim(0, 108)
        ax.grid(axis="y", linestyle=":", alpha=0.6)
        ax.legend(loc="upper right")

        for bar, score in zip(bars, scores):
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                bar.get_height() + 1.5,
                f"{score:.1f}",
                ha="center",
                va="bottom",
                fontsize=9,
            )

        fig.tight_layout()
        try:
            fig.savefig(output_path, dpi=150)
        except OSError as exc:
            raise PipelineError(f"Failed to save chart to '{output_path}': {exc}") from exc
    finally:
        plt.close(fig)

    return output_path


def run_book_pipeline(
    config: AppConfig,
    *,
    api_client: ApiClient | None = None,
    db: DatabaseManager | None = None,
    output_stream: TextIO | None = None,
) -> tuple[BookPipelineSummary, int]:
    """Fetch books from Open Library, persist in SQLite, and display stored records."""
    stream = output_stream if output_stream is not None else sys.stdout
    fetched = valid = invalid = inserted = duplicates = retrieved = 0

    try:
        params = {
            "q": config.book_query,
            "fields": "key,title,author_name,first_publish_year",
            "limit": config.book_limit,
        }
        if api_client is not None:
            docs = api_client.get_json(config.book_api_url, params=params, validator=validate_book_api_response)
        else:
            with ApiClient.from_config(config) as client:
                docs = client.get_json(config.book_api_url, params=params, validator=validate_book_api_response)

        fetched = len(docs)
        retrieved_at = utc_now_iso()
        seen_keys: set[str] = set()
        books_to_insert: list[BookRecord] = []
        in_batch_dups = 0

        for idx, doc in enumerate(docs, start=1):
            book, reason = parse_book_record(doc, source_url=config.book_api_url, retrieved_at=retrieved_at)
            if book is None:
                invalid += 1
                logger.warning("Rejected book #%d: %s", idx, reason)
                continue
            valid += 1
            if book.book_key in seen_keys:
                in_batch_dups += 1
                logger.info("Skipped duplicate work key in response: %s", book.book_key)
                continue
            seen_keys.add(book.book_key)
            books_to_insert.append(book)

        db_manager = db if db is not None else DatabaseManager(config.db_path)
        db_manager.initialize_schema()
        inserted, db_dups = db_manager.insert_books(books_to_insert)
        duplicates = in_batch_dups + db_dups

        stored = db_manager.fetch_all_books()
        retrieved = len(stored)
        _print_books(stored, stream)

        summary = BookPipelineSummary(fetched, valid, invalid, inserted, duplicates, retrieved, "SUCCESS")
        _print_book_summary(summary, stream)
        return summary, 0

    except PipelineError as exc:
        logger.error("Book pipeline failed: %s", exc)
        summary = BookPipelineSummary(fetched, valid, invalid, inserted, duplicates, retrieved, "FAILURE", str(exc))
        _print_book_summary(summary, stream)
        return summary, 1


def run_score_pipeline(
    config: AppConfig,
    *,
    api_client: ApiClient | None = None,
    output_stream: TextIO | None = None,
) -> tuple[ScorePipelineSummary, int]:
    """Fetch student scores, compute valid average, and save bar chart PNG."""
    stream = output_stream if output_stream is not None else sys.stdout
    fetched = valid_count = rejected = 0

    try:
        score_url = config.require_score_api_url()
        if api_client is not None:
            raw_students = api_client.get_json(score_url, validator=validate_score_api_response)
        else:
            with ApiClient.from_config(config) as client:
                raw_students = client.get_json(score_url, validator=validate_score_api_response)

        fetched = len(raw_students)
        valid_students: list[StudentScoreRecord] = []
        for idx, item in enumerate(raw_students, start=1):
            student, reason = parse_score_record(item)
            if student is None:
                rejected += 1
                logger.warning("Rejected score #%d: %s", idx, reason)
                continue
            valid_students.append(student)

        valid_count = len(valid_students)
        if valid_count == 0:
            msg = "No valid student score records available; skipping average and chart."
            logger.error(msg)
            summary = ScorePipelineSummary(fetched, 0, rejected, None, None, "FAILURE", msg)
            _print_score_summary(summary, stream)
            return summary, 1

        avg = sum(s.score for s in valid_students) / valid_count
        chart_path = _generate_score_chart(valid_students, avg, config.chart_output_path)
        summary = ScorePipelineSummary(fetched, valid_count, rejected, avg, chart_path, "SUCCESS")
        _print_score_summary(summary, stream)
        return summary, 0

    except PipelineError as exc:
        logger.error("Score pipeline failed: %s", exc)
        summary = ScorePipelineSummary(fetched, valid_count, rejected, None, None, "FAILURE", str(exc))
        _print_score_summary(summary, stream)
        return summary, 1


def run_user_csv_pipeline(
    config: AppConfig,
    *,
    db: DatabaseManager | None = None,
    output_stream: TextIO | None = None,
) -> tuple[UserCsvPipelineSummary, int]:
    """Read users CSV, validate rows, and insert unique users into SQLite."""
    stream = output_stream if output_stream is not None else sys.stdout
    read_count = valid_rows = invalid_rows = inserted = duplicates = 0

    try:
        rows = read_users_csv(config.users_csv_path)
        read_count = len(rows)

        seen_emails: set[str] = set()
        users_to_insert: list[UserRecord] = []
        in_csv_dups = 0

        for row_num, raw_row in rows:
            user, reason = parse_user_row(raw_row)
            if user is None:
                invalid_rows += 1
                logger.warning("Rejected CSV row #%d: %s", row_num, reason)
                continue
            valid_rows += 1
            if user.email in seen_emails:
                in_csv_dups += 1
                logger.info("Skipped CSV row #%d: duplicate email in file.", row_num)
                continue
            seen_emails.add(user.email)
            users_to_insert.append(user)

        db_manager = db if db is not None else DatabaseManager(config.db_path)
        db_manager.initialize_schema()
        inserted, db_dups = db_manager.insert_users(users_to_insert)
        duplicates = in_csv_dups + db_dups

        summary = UserCsvPipelineSummary(read_count, valid_rows, invalid_rows, inserted, duplicates, "SUCCESS")
        _print_user_summary(summary, stream)
        return summary, 0

    except PipelineError as exc:
        logger.error("CSV user pipeline failed: %s", exc)
        summary = UserCsvPipelineSummary(read_count, valid_rows, invalid_rows, inserted, duplicates, "FAILURE", str(exc))
        _print_user_summary(summary, stream)
        return summary, 1
