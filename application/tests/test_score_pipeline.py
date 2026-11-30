"""Tests for the student score pipeline and Agg bar chart output."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from src.api_client import ApiClient
from src.config import load_config
from src.main import main
from src.pipelines import run_score_pipeline


def _client(session: MagicMock) -> ApiClient:
    return ApiClient(max_attempts=3, session=session, sleep_fn=lambda _: None)


def test_score_pipeline_calculates_valid_average_and_generates_png(
    tmp_path: Path, response_factory
) -> None:
    chart_path = tmp_path / "charts" / "student_scores.png"
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(
        200,
        json_body={
            "students": [
                {"name": "Alice", "score": 80},
                {"name": "Bob", "score": 90.0},
                {"name": "Charlie", "score": 100},
                {"name": "Missing"},
                {"name": "NonNumeric", "score": "abc"},
                {"name": "Low", "score": -1},
                {"name": "High", "score": 101},
            ]
        },
    )

    cfg = load_config({"score_api_url": "https://api.example.com/scores", "chart_output_path": chart_path}, env={})
    out = io.StringIO()
    summary, code = run_score_pipeline(cfg, api_client=_client(session), output_stream=out)

    assert code == 0
    assert summary.status == "SUCCESS"
    assert summary.total_records_fetched == 7
    assert summary.valid_records == 3
    assert summary.rejected_records == 4
    assert summary.average_score == pytest.approx(90.0)
    assert chart_path.exists()
    assert chart_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(
    "students_payload",
    [
        [],
        [{"name": "Alice", "score": -5}, {"name": "Bob", "score": 120}],
    ],
)
def test_score_pipeline_empty_or_all_invalid_does_not_divide_or_plot(
    tmp_path: Path, response_factory, students_payload: list
) -> None:
    chart_path = tmp_path / "student_scores.png"
    session = MagicMock(spec=requests.Session)
    session.get.return_value = response_factory(200, json_body={"students": students_payload})

    cfg = load_config({"score_api_url": "https://api.example.com/scores", "chart_output_path": chart_path}, env={})
    out = io.StringIO()
    summary, code = run_score_pipeline(cfg, api_client=_client(session), output_stream=out)

    assert code == 1
    assert summary.status == "FAILURE"
    assert summary.average_score is None
    assert not chart_path.exists()
    assert "No valid student score records available" in out.getvalue()


def test_cli_scores_integration(tmp_path: Path, response_factory, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SCORE_API_URL", raising=False)
    chart_path = tmp_path / "student_scores.png"
    assert main(["scores", "--chart-output", str(chart_path)]) != 0

    mock_session = MagicMock(spec=requests.Session)
    mock_session.get.return_value = response_factory(
        200, json_body={"students": [{"name": "Ada", "score": 96}, {"name": "Alan", "score": 84}]}
    )
    with patch("src.api_client.requests.Session", return_value=mock_session):
        assert main(["scores", "--api-url", "https://api.example.com/scores", "--chart-output", str(chart_path)]) == 0
    assert chart_path.exists()
