"""Shared pytest fixtures and deterministic HTTP response factory."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
import requests

APP_ROOT = Path(__file__).resolve().parent.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from src.database import DatabaseManager


def make_http_response(
    status_code: int = 200,
    *,
    json_body: Any = None,
    text_body: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> requests.Response:
    """Build a requests.Response instance for offline tests."""
    resp = requests.Response()
    resp.status_code = status_code
    resp.headers.update(headers or {})
    if text_body is not None:
        resp._content = text_body.encode("utf-8")
    elif json_body is not None:
        resp._content = json.dumps(json_body).encode("utf-8")
    else:
        resp._content = b""
    resp.encoding = "utf-8"
    return resp


@pytest.fixture
def response_factory() -> Callable[..., requests.Response]:
    return make_http_response


@pytest.fixture
def tmp_db_path(tmp_path: Path) -> Path:
    return tmp_path / "db" / "test_pipeline.db"


@pytest.fixture
def db_manager(tmp_db_path: Path) -> DatabaseManager:
    return DatabaseManager(tmp_db_path)
