"""Unit tests for pure deterministic prediction bucket classification and scoring."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.predictions import scoring
from app.predictions.scoring import (
    POINTS_ADJACENT,
    POINTS_EXACT,
    POINTS_MISS,
    VALID_BUCKETS,
    bucket_of,
    score_prediction,
)


def test_scoring_constants_match_official_contract() -> None:
    assert VALID_BUCKETS == ("0-5", "6-10", "11+")
    assert POINTS_EXACT == 10
    assert POINTS_ADJACENT == 3
    assert POINTS_MISS == 0


def test_scoring_module_uses_stdlib_only() -> None:
    source = Path(scoring.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    allowed = {"__future__", "typing"}
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= allowed


@pytest.mark.parametrize(
    ("runs", "expected_bucket"),
    [
        (0, "0-5"),
        (5, "0-5"),
        (6, "6-10"),
        (10, "6-10"),
        (11, "11+"),
        (25, "11+"),
        (48, "11+"),
    ],
)
def test_bucket_of_boundaries(runs: int, expected_bucket: str) -> None:
    assert bucket_of(runs) == expected_bucket


@pytest.mark.parametrize("bad_runs", [-1, -100, True, False, 5.0, 6.5, "5", None])
def test_bucket_of_rejects_invalid_runs(bad_runs: object) -> None:
    with pytest.raises(ValueError, match="non-negative integer"):
        bucket_of(bad_runs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("predicted_bucket", "actual_runs", "expected_points"),
    [
        # 0-5 vs all buckets (including 5 vs 6 and 10 vs 11 boundaries)
        ("0-5", 0, 10),
        ("0-5", 5, 10),
        ("0-5", 6, 3),
        ("0-5", 10, 3),
        ("0-5", 11, 0),
        ("0-5", 25, 0),
        # 6-10 vs all buckets
        ("6-10", 0, 3),
        ("6-10", 5, 3),
        ("6-10", 6, 10),
        ("6-10", 10, 10),
        ("6-10", 11, 3),
        ("6-10", 25, 3),
        # 11+ vs all buckets
        ("11+", 0, 0),
        ("11+", 5, 0),
        ("11+", 6, 3),
        ("11+", 10, 3),
        ("11+", 11, 10),
        ("11+", 25, 10),
    ],
)
def test_score_prediction_complete_3x3_matrix_and_boundaries(
    predicted_bucket: str,
    actual_runs: int,
    expected_points: int,
) -> None:
    assert score_prediction(predicted_bucket, actual_runs) == expected_points


@pytest.mark.parametrize(
    "bad_bucket",
    ["", "0-6", "12+", " 0-5", "6-10 ", "11", "low", "11-15", None],
)
def test_score_prediction_rejects_invalid_bucket(bad_bucket: object) -> None:
    with pytest.raises(ValueError, match="predicted_bucket must be one of"):
        score_prediction(bad_bucket, 6)  # type: ignore[arg-type]


def test_score_prediction_rejects_negative_actual_runs() -> None:
    with pytest.raises(ValueError, match="non-negative integer"):
        score_prediction("0-5", -1)
