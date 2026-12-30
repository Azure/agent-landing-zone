from datetime import datetime, timezone

import pytest

from util.azure_retry import (
    RetryExhaustedError,
    TransientAzureError,
    is_transient_status,
    parse_retry_after,
    retry_safe_read,
)


class FakeClock:
    def __init__(self):
        self.value = 0.0
        self.delays = []

    def now(self):
        return self.value

    def sleep(self, delay):
        self.delays.append(delay)
        self.value += delay


def test_retry_safe_read_retries_typed_failure_with_bounded_jitter():
    clock = FakeClock()
    calls = []

    def operation(remaining):
        calls.append(remaining)
        if len(calls) == 1:
            raise TransientAzureError("ServiceUnavailable", status_code=503)
        return "ready"

    result = retry_safe_read(
        operation,
        description="Search status read",
        timeout_seconds=20,
        sleep=clock.sleep,
        clock=clock.now,
        random_value=lambda: 0.5,
    )

    assert result == "ready"
    assert len(calls) == 2
    assert calls[0] == 20
    assert calls[1] == 19.5
    assert clock.delays == [0.5]


def test_retry_safe_read_exhausts_attempts_without_exposing_error_body():
    clock = FakeClock()
    calls = 0

    def operation(_remaining):
        nonlocal calls
        calls += 1
        raise TransientAzureError("TooManyRequests", status_code=429)

    with pytest.raises(RetryExhaustedError, match="after 3 attempt") as error:
        retry_safe_read(
            operation,
            description="Egress GET",
            sleep=clock.sleep,
            clock=clock.now,
            random_value=lambda: 0.5,
        )

    assert calls == 3
    assert clock.delays == [0.5, 1.0]
    assert "response body" not in str(error.value)


def test_retry_after_is_honored_and_not_shortened_to_fallback_cap():
    clock = FakeClock()
    calls = 0

    def operation(_remaining):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TransientAzureError("ServiceUnavailable", retry_after_seconds=12)
        return True

    assert retry_safe_read(
        operation,
        description="Search GET",
        timeout_seconds=20,
        sleep=clock.sleep,
        clock=clock.now,
    )
    assert clock.delays == [12]


def test_retry_safe_read_does_not_retry_untyped_errors_or_wait_past_budget():
    calls = 0

    def permanent(_remaining):
        nonlocal calls
        calls += 1
        raise PermissionError("denied")

    with pytest.raises(PermissionError):
        retry_safe_read(permanent, description="read", sleep=lambda _: None)
    assert calls == 1

    clock = FakeClock()

    with pytest.raises(RetryExhaustedError):
        retry_safe_read(
            lambda _remaining: (_ for _ in ()).throw(
                TransientAzureError("ServerBusy", retry_after_seconds=20)
            ),
            description="read",
            timeout_seconds=10,
            sleep=clock.sleep,
            clock=clock.now,
        )
    assert clock.delays == []


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
def test_transient_statuses(status):
    assert is_transient_status(status)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 501, 505])
def test_permanent_statuses(status):
    assert not is_transient_status(status)


def test_parse_retry_after_delta_and_http_date():
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    assert parse_retry_after("3.5", now=now) == 3.5
    assert parse_retry_after("Wed, 30 Dec 2026 12:00:05 GMT", now=now) == 5
    assert parse_retry_after("not-a-delay", now=now) is None
