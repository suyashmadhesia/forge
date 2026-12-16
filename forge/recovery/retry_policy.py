"""Deterministic bounded retry delay calculation."""

import random


def retry_delay_seconds(
    attempt_count: int,
    base_seconds: float = 1,
    max_seconds: float = 60,
    jitter: float = 0,
    random_source: random.Random | None = None,
) -> float:
    if attempt_count < 1:
        raise ValueError("attempt_count must be at least 1")
    if base_seconds <= 0 or max_seconds < base_seconds:
        raise ValueError("retry backoff bounds are invalid")
    if not 0 <= jitter <= 1:
        raise ValueError("jitter must be between 0 and 1")
    delay = min(base_seconds * (2 ** (attempt_count - 1)), max_seconds)
    if jitter:
        source = random_source or random.Random()  # noqa: S311 - scheduling jitter, not security
        delay *= 1 - source.uniform(0, jitter)
    return float(delay)
