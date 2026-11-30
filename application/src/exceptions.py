"""Custom exceptions for explicit pipeline error handling."""

from __future__ import annotations


class PipelineError(Exception):
    """Base exception for expected pipeline failures."""


class ConfigurationError(PipelineError):
    """Raised when configuration values or CLI arguments are invalid."""


class ApiRequestError(PipelineError):
    """Raised when an HTTP request fails due to network, timeout, or HTTP error status."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        attempts: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.attempts = attempts


class ApiResponseError(PipelineError):
    """Raised when an HTTP 2xx response has an empty body, invalid JSON, or unexpected shape."""


class ValidationError(PipelineError):
    """Raised when data violates required validation rules."""


class DatabaseError(PipelineError):
    """Raised when SQLite connection, transaction, or query execution fails."""


class CsvError(PipelineError):
    """Raised when a CSV file is missing, empty, unreadable, or lacks required headers."""
