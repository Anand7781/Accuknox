"""Tests for reusable ApiClient timeouts, retries, and response checks."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
import requests

from src.api_client import ApiClient, parse_retry_after
from src.exceptions import ApiRequestError, ApiResponseError
from src.validators import validate_book_api_response


def test_successful_http_200_passes_timeout(response_factory) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(
        200, json_body={"docs": [{"key": "/works/OL1W", "title": "Clean Code"}]}
    )

    client = ApiClient(connect_timeout=3.0, read_timeout=7.0, session=session)
    docs = client.get_json("https://openlibrary.org/search.json", validator=validate_book_api_response)

    assert len(docs) == 1
    assert session.get.call_args.kwargs["timeout"] == (3.0, 7.0)


def test_http_429_respects_retry_after_and_succeeds(response_factory) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.side_effect = [
        response_factory(429, headers={"Retry-After": "2"}),
        response_factory(200, json_body={"students": []}),
    ]
    sleeps: list[float] = []

    client = ApiClient(max_attempts=3, session=session, sleep_fn=sleeps.append)
    assert client.get_json("https://api.example.com/scores") == {"students": []}
    assert sleeps == [2.0]
    assert parse_retry_after("-1") is None
    assert parse_retry_after("bad") is None


def test_http_500_recovers_on_retry(response_factory) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.side_effect = [
        response_factory(500),
        response_factory(200, json_body={"docs": []}),
    ]
    sleeps: list[float] = []

    client = ApiClient(max_attempts=3, session=session, sleep_fn=sleeps.append)
    assert client.get_json("https://openlibrary.org/search.json", validator=validate_book_api_response) == []
    assert session.get.call_count == 2
    assert len(sleeps) == 1


@pytest.mark.parametrize("status_code", [500, 502, 503, 504])
def test_persistent_5xx_exhausts_max_3_attempts(response_factory, status_code: int) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(status_code)
    sleeps: list[float] = []

    client = ApiClient(max_attempts=3, session=session, sleep_fn=sleeps.append)
    with pytest.raises(ApiRequestError) as exc_info:
        client.get_json("https://openlibrary.org/search.json")

    assert exc_info.value.status_code == status_code
    assert session.get.call_count == 3
    assert len(sleeps) == 2


@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
def test_non_retryable_4xx_fails_without_retry(response_factory, status_code: int) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(status_code)

    client = ApiClient(max_attempts=3, session=session, sleep_fn=lambda _: None)
    with pytest.raises(ApiRequestError) as exc_info:
        client.get_json("https://openlibrary.org/search.json")

    assert exc_info.value.status_code == status_code
    assert session.get.call_count == 1


def test_timeout_and_connection_error_retry() -> None:
    session = MagicMock(spec=requests.Session)
    session.get.side_effect = requests.exceptions.ConnectTimeout("timed out")
    client = ApiClient(max_attempts=3, session=session, sleep_fn=lambda _: None)

    with pytest.raises(ApiRequestError):
        client.get_json("https://openlibrary.org/search.json")
    assert session.get.call_count == 3

    session.reset_mock()
    session.get.side_effect = requests.exceptions.ConnectionError("reset")
    with pytest.raises(ApiRequestError):
        client.get_json("https://openlibrary.org/search.json")
    assert session.get.call_count == 3


def test_invalid_json_and_empty_body_do_not_retry(response_factory) -> None:
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(200, text_body="{bad-json")
    client = ApiClient(max_attempts=3, session=session)

    with pytest.raises(ApiResponseError, match="invalid JSON"):
        client.get_json("https://openlibrary.org/search.json")
    assert session.get.call_count == 1

    session.reset_mock()
    session.get.return_value = response_factory(200, text_body="   ")
    with pytest.raises(ApiResponseError, match="empty response"):
        client.get_json("https://openlibrary.org/search.json")
    assert session.get.call_count == 1


def test_missing_docs_and_docs_not_list_raise_api_response_error(response_factory) -> None:
    session = MagicMock(spec=requests.Session)
    client = ApiClient(max_attempts=3, session=session)

    session.get.return_value = response_factory(200, json_body={"numFound": 0})
    with pytest.raises(ApiResponseError, match="missing required 'docs'"):
        client.get_json("https://openlibrary.org/search.json", validator=validate_book_api_response)

    session.get.return_value = response_factory(200, json_body={"docs": "not-a-list"})
    with pytest.raises(ApiResponseError, match="must be a list"):
        client.get_json("https://openlibrary.org/search.json", validator=validate_book_api_response)


def test_logs_status_and_duration_without_response_body(
    response_factory, caplog: pytest.LogCaptureFixture
) -> None:
    secret_marker = "DO_NOT_LOG_BODY_MARKER"
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(
        200, json_body={"docs": [{"key": "/works/OL1W", "title": secret_marker}]}
    )

    client = ApiClient(session=session)
    with caplog.at_level(logging.INFO):
        client.get_json("https://openlibrary.org/search.json", validator=validate_book_api_response)

    assert "HTTP 200" in caplog.text
    assert "duration_ms=" in caplog.text
    assert secret_marker not in caplog.text
