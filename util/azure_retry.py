"""Bounded retries for explicitly classified, safe Azure reads."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import math
import random
import re
import time
from collections.abc import Callable
from typing import TypeVar

LOGGER = logging.getLogger(__name__)
T = TypeVar("T")


class TransientAzureError(Exception):
    """A safe read failed with an explicitly classified transient condition."""

    def __init__(
        self,
        code: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        self.code = code if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code) else "TransientFailure"
        self.status_code = status_code if status_code is not None and 100 <= status_code <= 599 else None
        self.retry_after_seconds = (
            retry_after_seconds
            if retry_after_seconds is not None
            and math.isfinite(retry_after_seconds)
            and retry_after_seconds >= 0
            else None
        )
        super().__init__(self.code)


class RetryExhaustedError(RuntimeError):
    """A safe read exhausted its bounded retry policy."""

    def __init__(self, description: str, attempts: int, failure: TransientAzureError) -> None:
        self.attempts = attempts
        self.failure = failure
        status = f", HTTP {failure.status_code}" if failure.status_code is not None else ""
        super().__init__(
            f"{description} failed after {attempts} attempt(s) "
            f"(transient code {failure.code}{status})."
        )


def is_transient_status(status_code: int) -> bool:
    """Recognize retryable HTTP statuses; authorization and other 4xx fail fast."""
    return status_code in (408, 429) or (
        500 <= status_code < 600 and status_code not in (501, 505)
    )


def parse_retry_after(
    value: str | None, *, now: datetime | None = None,
) -> float | None:
    """Parse Retry-After delta-seconds or HTTP-date into a nonnegative delay."""
    if not value:
        return None
    try:
        delay = float(value.strip())
        return delay if math.isfinite(delay) and delay >= 0 else None
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_at - current).total_seconds())


def retry_safe_read(
    operation: Callable[[float], T],
    *,
    description: str,
    max_attempts: int = 3,
    timeout_seconds: float = 180,
    base_delay_seconds: float = 1,
    max_delay_seconds: float = 8,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] | None = None,
    random_value: Callable[[], float] | None = None,
) -> T:
    """Retry only typed transient failures within a monotonic operation budget.

    ``operation`` receives the remaining budget so each transport can constrain
    its own request timeout. Unknown failures propagate without a retry.
    """
    if not description.strip():
        raise ValueError("A retry operation description is required.")
    if max_attempts < 1 or timeout_seconds <= 0:
        raise ValueError("Retry attempts and timeout must be positive.")
    if base_delay_seconds < 0 or max_delay_seconds < 0:
        raise ValueError("Retry delays cannot be negative.")

    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    random_value = random_value or random.random
    deadline = clock() + timeout_seconds
    attempts = 0

    while attempts < max_attempts:
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError(f"{description} exceeded its retry time budget.")
        attempts += 1
        try:
            return operation(remaining)
        except TransientAzureError as failure:
            remaining = deadline - clock()
            if attempts >= max_attempts or remaining <= 0:
                raise RetryExhaustedError(description, attempts, failure) from failure

            if failure.retry_after_seconds is not None:
                delay = failure.retry_after_seconds
            else:
                ceiling = min(max_delay_seconds, base_delay_seconds * 2 ** (attempts - 1))
                delay = ceiling * min(1.0, max(0.0, random_value()))
            if delay >= remaining:
                raise RetryExhaustedError(description, attempts, failure) from failure

            status = f", HTTP {failure.status_code}" if failure.status_code is not None else ""
            LOGGER.warning(
                "%s encountered transient code %s%s; retrying attempt %d/%d in %.1f seconds.",
                description, failure.code, status, attempts + 1, max_attempts, delay,
            )
            sleep(delay)

    raise AssertionError("Retry loop exited without returning or raising.")
