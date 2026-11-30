"""Configuration loading and validation."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.exceptions import ConfigurationError

DEFAULT_BOOK_API_URL = "https://openlibrary.org/search.json"
DEFAULT_BOOK_QUERY = "python programming"
DEFAULT_BOOK_LIMIT = 20
MAX_BOOK_LIMIT = 100
DEFAULT_CONNECT_TIMEOUT = 5.0
DEFAULT_READ_TIMEOUT = 10.0
DEFAULT_MAX_ATTEMPTS = 3
MAX_ALLOWED_ATTEMPTS = 3
DEFAULT_DB_PATH = Path("output/pipeline.db")
DEFAULT_CHART_OUTPUT_PATH = Path("output/student_scores.png")
DEFAULT_USERS_CSV_PATH = Path("data/users.csv")
DEFAULT_LOG_LEVEL = "INFO"

VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


def validate_url(
    url: Any,
    *,
    allow_insecure_http: bool = False,
    field_name: str = "URL",
) -> str:
    """Validate an API URL and enforce HTTPS by default."""
    if not isinstance(url, str) or not url.strip():
        raise ConfigurationError(f"{field_name} must be a non-empty string.")

    cleaned = url.strip()
    if any(ch.isspace() for ch in cleaned):
        raise ConfigurationError(f"{field_name} must not contain whitespace.")

    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    allowed = ("https", "http") if allow_insecure_http else ("https",)
    if scheme not in allowed:
        raise ConfigurationError(
            f"{field_name} must use HTTPS by default (got '{parsed.scheme}')."
        )
    if not parsed.netloc or not parsed.hostname:
        raise ConfigurationError(f"{field_name} must include a valid host.")
    return cleaned


def ensure_parent_dir(path: Path) -> None:
    """Create parent directory only right before writing output files."""
    if str(path) == ":memory:":
        return
    if str(path.parent) and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)


def _validate_path(value: Any, field_name: str, *, allow_memory: bool = False) -> Path:
    if isinstance(value, str):
        if not value.strip():
            raise ConfigurationError(f"{field_name} must not be empty.")
        path = Path(value.strip())
    elif isinstance(value, Path):
        path = value
    else:
        raise ConfigurationError(f"{field_name} must be a valid path.")

    if allow_memory and str(path) == ":memory:":
        return path
    if str(path) in {"", ".", ".."}:
        raise ConfigurationError(f"{field_name} must point to a file.")
    if path.exists() and path.is_dir():
        raise ConfigurationError(f"{field_name} points to an existing directory: {path}")
    return path


def _parse_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        raise ConfigurationError(f"{field_name} must be an integer, not boolean.")
    try:
        return int(value) if isinstance(value, (int, str)) else -999999
    except ValueError as exc:
        raise ConfigurationError(f"{field_name} must be an integer (got '{value}').") from exc


def _parse_positive_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool):
        raise ConfigurationError(f"{field_name} must be a number, not boolean.")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"{field_name} must be a number (got '{value}').") from exc
    if not math.isfinite(num) or num <= 0:
        raise ConfigurationError(f"{field_name} must be finite and > 0.")
    return num


def _parse_bool(value: Any, field_name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    raise ConfigurationError(f"{field_name} must be a boolean (got '{value}').")


@dataclass(frozen=True)
class AppConfig:
    """Immutable, validated runtime configuration."""

    book_api_url: str = DEFAULT_BOOK_API_URL
    score_api_url: str | None = None
    book_query: str = DEFAULT_BOOK_QUERY
    book_limit: int = DEFAULT_BOOK_LIMIT
    db_path: Path = DEFAULT_DB_PATH
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT
    read_timeout: float = DEFAULT_READ_TIMEOUT
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    chart_output_path: Path = DEFAULT_CHART_OUTPUT_PATH
    users_csv_path: Path = DEFAULT_USERS_CSV_PATH
    log_level: str = DEFAULT_LOG_LEVEL
    allow_insecure_http: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.allow_insecure_http, bool):
            raise ConfigurationError("allow_insecure_http must be a boolean.")
        validate_url(
            self.book_api_url,
            allow_insecure_http=self.allow_insecure_http,
            field_name="book_api_url",
        )
        if self.score_api_url is not None:
            validate_url(
                self.score_api_url,
                allow_insecure_http=self.allow_insecure_http,
                field_name="score_api_url",
            )
        if not isinstance(self.book_query, str) or not self.book_query.strip():
            raise ConfigurationError("book_query must be a non-empty string.")
        if isinstance(self.book_limit, bool) or not isinstance(self.book_limit, int):
            raise ConfigurationError("book_limit must be an integer.")
        if not (1 <= self.book_limit <= MAX_BOOK_LIMIT):
            raise ConfigurationError(f"book_limit must be between 1 and {MAX_BOOK_LIMIT}.")
        if isinstance(self.max_attempts, bool) or not isinstance(self.max_attempts, int):
            raise ConfigurationError("max_attempts must be an integer.")
        if not (1 <= self.max_attempts <= MAX_ALLOWED_ATTEMPTS):
            raise ConfigurationError(f"max_attempts must be between 1 and {MAX_ALLOWED_ATTEMPTS}.")

        _parse_positive_float(self.connect_timeout, "connect_timeout")
        _parse_positive_float(self.read_timeout, "read_timeout")
        _validate_path(self.db_path, "db_path", allow_memory=True)
        _validate_path(self.chart_output_path, "chart_output_path")
        _validate_path(self.users_csv_path, "users_csv_path")

        if not isinstance(self.log_level, str) or self.log_level.upper() not in VALID_LOG_LEVELS:
            raise ConfigurationError(f"log_level must be one of {sorted(VALID_LOG_LEVELS)}.")

    def require_score_api_url(self) -> str:
        """Return configured score API URL or raise ConfigurationError if missing."""
        if self.score_api_url is None:
            raise ConfigurationError(
                "SCORE_API_URL is not configured. Set SCORE_API_URL or pass --api-url."
            )
        return self.score_api_url


def load_config(
    overrides: Mapping[str, Any] | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> AppConfig:
    """Build and validate AppConfig from defaults, environment variables, and CLI overrides."""
    source_env = os.environ if env is None else env
    values: dict[str, Any] = {
        "book_api_url": source_env.get("BOOK_API_URL", DEFAULT_BOOK_API_URL),
        "score_api_url": source_env.get("SCORE_API_URL"),
        "book_query": source_env.get("BOOK_QUERY", DEFAULT_BOOK_QUERY),
        "book_limit": source_env.get("BOOK_LIMIT", DEFAULT_BOOK_LIMIT),
        "db_path": source_env.get("DB_PATH", DEFAULT_DB_PATH),
        "connect_timeout": source_env.get("CONNECT_TIMEOUT", DEFAULT_CONNECT_TIMEOUT),
        "read_timeout": source_env.get("READ_TIMEOUT", DEFAULT_READ_TIMEOUT),
        "max_attempts": source_env.get("MAX_ATTEMPTS", DEFAULT_MAX_ATTEMPTS),
        "chart_output_path": source_env.get("CHART_OUTPUT_PATH", DEFAULT_CHART_OUTPUT_PATH),
        "users_csv_path": source_env.get("USERS_CSV_PATH", DEFAULT_USERS_CSV_PATH),
        "log_level": source_env.get("LOG_LEVEL", DEFAULT_LOG_LEVEL),
        "allow_insecure_http": source_env.get("ALLOW_INSECURE_HTTP", False),
    }

    if overrides:
        for key, val in overrides.items():
            if val is not None:
                if key not in values:
                    raise ConfigurationError(f"Unknown configuration option: '{key}'.")
                values[key] = val

    return AppConfig(
        book_api_url=str(values["book_api_url"]).strip(),
        score_api_url=(
            str(values["score_api_url"]).strip()
            if values["score_api_url"] is not None
            else None
        ),
        book_query=str(values["book_query"]).strip(),
        book_limit=_parse_int(values["book_limit"], "book_limit"),
        db_path=_validate_path(values["db_path"], "db_path", allow_memory=True),
        connect_timeout=_parse_positive_float(values["connect_timeout"], "connect_timeout"),
        read_timeout=_parse_positive_float(values["read_timeout"], "read_timeout"),
        max_attempts=_parse_int(values["max_attempts"], "max_attempts"),
        chart_output_path=_validate_path(values["chart_output_path"], "chart_output_path"),
        users_csv_path=_validate_path(values["users_csv_path"], "users_csv_path"),
        log_level=str(values["log_level"]).strip().upper(),
        allow_insecure_http=_parse_bool(values["allow_insecure_http"], "allow_insecure_http"),
    )
