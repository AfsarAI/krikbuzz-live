"""Pure deterministic prediction bucket classification and scoring rules."""

from __future__ import annotations

from typing import Literal

PredictionBucket = Literal["0-5", "6-10", "11+"]

VALID_BUCKETS: tuple[PredictionBucket, ...] = ("0-5", "6-10", "11+")
_BUCKET_ORDER: dict[str, int] = {bucket: idx for idx, bucket in enumerate(VALID_BUCKETS)}

POINTS_EXACT = 10
POINTS_ADJACENT = 3
POINTS_MISS = 0


def bucket_of(runs: int) -> PredictionBucket:
    """Classify total runs scored in an over into the official prediction bucket."""
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 0:
        raise ValueError(f"runs must be a non-negative integer, got {runs!r}")
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> int:
    """Score a predicted bucket against actual over runs (10 exact, 3 adjacent, 0 miss)."""
    if predicted_bucket not in _BUCKET_ORDER:
        raise ValueError(
            f"predicted_bucket must be one of {VALID_BUCKETS}, got {predicted_bucket!r}"
        )
    winning_bucket = bucket_of(actual_runs)
    distance = abs(_BUCKET_ORDER[predicted_bucket] - _BUCKET_ORDER[winning_bucket])
    if distance == 0:
        return POINTS_EXACT
    if distance == 1:
        return POINTS_ADJACENT
    return POINTS_MISS
