"""Command-line entry point for the ingestion pipelines."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import load_config
from src.exceptions import ConfigurationError
from src.pipelines import run_book_pipeline, run_score_pipeline, run_user_csv_pipeline


def configure_logging(log_level: str) -> None:
    """Configure standard-library logging to stderr."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
        stream=sys.stderr,
        force=True,
    )


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser with books, scores, and users subcommands."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db-path", default=None, help="SQLite database path.")
    common.add_argument("--log-level", default=None, help="Logging level (DEBUG..CRITICAL).")
    common.add_argument(
        "--allow-insecure-http",
        action="store_true",
        default=None,
        help="Allow http:// URLs for local testing.",
    )

    parser = argparse.ArgumentParser(prog="ingest", description="Data ingestion CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    books = subparsers.add_parser("books", parents=[common], help="Ingest books from Open Library.")
    books.add_argument("--query", default=None, help="Search query.")
    books.add_argument("--limit", type=int, default=None, help="Max records (1-100).")
    books.add_argument("--api-url", default=None, help="Book API URL.")
    books.add_argument("--connect-timeout", type=float, default=None, help="Connect timeout (s).")
    books.add_argument("--read-timeout", type=float, default=None, help="Read timeout (s).")
    books.add_argument("--max-attempts", type=int, default=None, help="Max HTTP attempts (1-3).")

    scores = subparsers.add_parser("scores", parents=[common], help="Plot valid student scores.")
    scores.add_argument("--api-url", default=None, help="Student score API URL.")
    scores.add_argument("--chart-output", default=None, help="Output PNG path.")
    scores.add_argument("--connect-timeout", type=float, default=None, help="Connect timeout (s).")
    scores.add_argument("--read-timeout", type=float, default=None, help="Read timeout (s).")
    scores.add_argument("--max-attempts", type=int, default=None, help="Max HTTP attempts (1-3).")

    users = subparsers.add_parser("users", parents=[common], help="Import users from CSV.")
    users.add_argument("--csv-path", default=None, help="Path to users CSV file.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse CLI arguments, validate configuration, and run the selected pipeline."""
    args = build_parser().parse_args(argv)
    overrides: dict[str, Any] = {
        "db_path": getattr(args, "db_path", None),
        "log_level": getattr(args, "log_level", None),
        "allow_insecure_http": getattr(args, "allow_insecure_http", None),
    }
    if args.command == "books":
        overrides.update(
            {
                "book_query": args.query,
                "book_limit": args.limit,
                "book_api_url": args.api_url,
                "connect_timeout": args.connect_timeout,
                "read_timeout": args.read_timeout,
                "max_attempts": args.max_attempts,
            }
        )
    elif args.command == "scores":
        overrides.update(
            {
                "score_api_url": args.api_url,
                "chart_output_path": args.chart_output,
                "connect_timeout": args.connect_timeout,
                "read_timeout": args.read_timeout,
                "max_attempts": args.max_attempts,
            }
        )
    elif args.command == "users":
        overrides["users_csv_path"] = args.csv_path

    try:
        config = load_config(overrides)
    except ConfigurationError as exc:
        configure_logging("ERROR")
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    configure_logging(config.log_level)

    if args.command == "books":
        _, code = run_book_pipeline(config)
        return code
    if args.command == "scores":
        _, code = run_score_pipeline(config)
        return code
    if args.command == "users":
        _, code = run_user_csv_pipeline(config)
        return code
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
