"""Reusable HTTP JSON client with timeouts and bounded transient retries."""

from __future__ import annotations

import json
import logging
import math
import random
import time
from collections.abc import Callable, Mapping
from typing import Any, TypeVar

import requests

from src.config import AppConfig, validate_url
from src.exceptions import ApiRequestError, ApiResponseError, ConfigurationError

logger = logging.getLogger(__name__)

T = TypeVar("T")

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_AFTER_SECONDS = 60.0


def parse_retry_after(header_value: str | None) -> float | None:
    """Parse a numeric Retry-After header (seconds) into a bounded non-negative delay."""
    if not header_value or not header_value.strip():
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return min(seconds, MAX_RETRY_AFTER_SECONDS)


class ApiClient:
    """HTTPS-first JSON client with explicit timeouts and bounded retries."""

    def __init__(
        self,
        *,
        connect_timeout: float = 5.0,
        read_timeout: float = 10.0,
        max_attempts: int = 3,
        allow_insecure_http: bool = False,
        session: requests.Session | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1 or max_attempts > 3:
            raise ConfigurationError("max_attempts must be between 1 and 3.")
        if connect_timeout <= 0 or read_timeout <= 0:
            raise ConfigurationError("Timeouts must be > 0.")

        self._connect_timeout = float(connect_timeout)
        self._read_timeout = float(read_timeout)
        self._max_attempts = max_attempts
        self._allow_insecure_http = allow_insecure_http
        self._owns_session = session is None
        self._session = session if session is not None else requests.Session()
        self._sleep = sleep_fn

    @classmethod
    def from_config(
        cls,
        config: AppConfig,
        *,
        session: requests.Session | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> ApiClient:
        """Create an ApiClient using validated AppConfig settings."""
        return cls(
            connect_timeout=config.connect_timeout,
            read_timeout=config.read_timeout,
            max_attempts=config.max_attempts,
            allow_insecure_http=config.allow_insecure_http,
            session=session,
            sleep_fn=sleep_fn,
        )

    def __enter__(self) -> ApiClient:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the HTTP session when owned by this client."""
        if self._owns_session:
            self._session.close()

    def _backoff_delay(self, attempt: int) -> float:
        return 0.5 * (2 ** (attempt - 1)) + random.uniform(0.0, 0.3)

    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        validator: Callable[[Any], T] | None = None,
    ) -> Any:
        """Fetch JSON from an API URL, retrying only transient network/HTTP errors."""
        try:
            validated_url = validate_url(
                url,
                allow_insecure_http=self._allow_insecure_http,
                field_name="API URL",
            )
        except ConfigurationError as exc:
            raise ApiRequestError(str(exc)) from exc

        timeout = (self._connect_timeout, self._read_timeout)
        last_error: ApiRequestError | None = None
        response: requests.Response | None = None

        for attempt in range(1, self._max_attempts + 1):
            start = time.monotonic()
            logger.info("HTTP GET attempt %d/%d url=%s", attempt, self._max_attempts, validated_url)
            try:
                resp = self._session.get(
                    validated_url,
                    params=params,
                    timeout=timeout,
                    headers={"Accept": "application/json"},
                )
            except requests.exceptions.SSLError as exc:
                raise ApiRequestError(f"TLS verification failed for {validated_url}: {exc}") from exc
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                duration_ms = (time.monotonic() - start) * 1000.0
                logger.warning(
                    "Transient network failure attempt=%d/%d duration_ms=%.1f error=%s",
                    attempt,
                    self._max_attempts,
                    duration_ms,
                    exc,
                )
                last_error = ApiRequestError(
                    f"Network error contacting {validated_url} on attempt {attempt}/{self._max_attempts}: {exc}",
                    attempts=attempt,
                )
                if attempt < self._max_attempts:
                    self._sleep(self._backoff_delay(attempt))
                    continue
                raise last_error from exc
            except requests.exceptions.RequestException as exc:
                raise ApiRequestError(f"Request failed for {validated_url}: {exc}", attempts=attempt) from exc

            duration_ms = (time.monotonic() - start) * 1000.0
            if 200 <= resp.status_code < 300:
                logger.info("HTTP %d url=%s duration_ms=%.1f", resp.status_code, validated_url, duration_ms)
                response = resp
                break

            if resp.status_code in RETRYABLE_STATUS_CODES:
                logger.warning(
                    "Retryable HTTP %d attempt=%d/%d duration_ms=%.1f",
                    resp.status_code,
                    attempt,
                    self._max_attempts,
                    duration_ms,
                )
                last_error = ApiRequestError(
                    f"API returned HTTP {resp.status_code} after {attempt} attempt(s).",
                    status_code=resp.status_code,
                    attempts=attempt,
                )
                if attempt < self._max_attempts:
                    delay = (
                        parse_retry_after(resp.headers.get("Retry-After"))
                        if resp.status_code == 429
                        else None
                    )
                    self._sleep(delay if delay is not None else self._backoff_delay(attempt))
                    continue
                raise last_error

            logger.error("Non-retryable HTTP %d url=%s duration_ms=%.1f", resp.status_code, validated_url, duration_ms)
            raise ApiRequestError(
                f"API returned non-retryable HTTP {resp.status_code}.",
                status_code=resp.status_code,
                attempts=attempt,
            )

        if response is None:
            raise last_error or ApiRequestError("API request failed.")

        if not response.text.strip():
            raise ApiResponseError("API returned an empty response body.")

        try:
            payload = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ApiResponseError(f"API returned invalid JSON: {exc}") from exc

        if validator is not None:
            return validator(payload)
        if not isinstance(payload, (dict, list)):
            raise ApiResponseError(f"Unexpected JSON root type: {type(payload).__name__}.")
        return payload
