"""Tests for configuration loading and validation."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from src.config import AppConfig, load_config
from src.exceptions import ConfigurationError


def test_default_config_is_valid_and_immutable() -> None:
    cfg = load_config(env={})
    assert cfg.book_api_url == "https://openlibrary.org/search.json"
    assert cfg.score_api_url is None
    assert cfg.book_limit == 20
    assert cfg.max_attempts == 3

    with pytest.raises(FrozenInstanceError):
        cfg.book_limit = 50  # type: ignore[misc]


def test_load_config_does_not_create_output_directories(tmp_path: Path) -> None:
    db_file = tmp_path / "missing_dir" / "db.sqlite"
    cfg = load_config({"db_path": db_file}, env={})
    assert not db_file.parent.exists()


@pytest.mark.parametrize(
    "bad_url",
    ["", "   ", "http://openlibrary.org/search.json", "ftp://x.com", "https://", "bad url"],
)
def test_rejects_invalid_or_insecure_url(bad_url: str) -> None:
    with pytest.raises(ConfigurationError):
        load_config({"book_api_url": bad_url}, env={})


def test_allows_http_when_allow_insecure_http_enabled() -> None:
    cfg = load_config(
        {"score_api_url": "http://127.0.0.1:8080/scores", "allow_insecure_http": True},
        env={},
    )
    assert cfg.score_api_url == "http://127.0.0.1:8080/scores"


@pytest.mark.parametrize("bad_limit", [0, -1, 101, "abc", True])
def test_rejects_invalid_book_limit(bad_limit: object) -> None:
    with pytest.raises(ConfigurationError):
        load_config({"book_limit": bad_limit}, env={})


@pytest.mark.parametrize("bad_attempts", [0, 4, "nope", True])
def test_rejects_invalid_max_attempts(bad_attempts: object) -> None:
    with pytest.raises(ConfigurationError):
        load_config({"max_attempts": bad_attempts}, env={})


@pytest.mark.parametrize("bad_timeout", [0, -1.0, float("nan"), float("inf"), True])
def test_rejects_invalid_timeouts(bad_timeout: object) -> None:
    with pytest.raises(ConfigurationError):
        load_config({"connect_timeout": bad_timeout}, env={})


def test_rejects_existing_directory_as_file_path(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        load_config({"db_path": tmp_path}, env={})


def test_require_score_api_url_raises_when_unset() -> None:
    with pytest.raises(ConfigurationError):
        AppConfig().require_score_api_url()
