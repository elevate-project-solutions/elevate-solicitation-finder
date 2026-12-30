from datetime import UTC, datetime, timedelta

import pytest

from app.collectors.addenda.monitor import CheckResult, check_schedule


@pytest.mark.parametrize("status", ["success", "changed", "unchanged"])
def test_success_schedules_daily_check(status):
    now = datetime.now(UTC)
    assert check_schedule(
        CheckResult(status), 2, max_attempts=3, now=now,
    ) == (0, now + timedelta(hours=24))


def test_retry_backoff_and_exhaustion():
    now = datetime.now(UTC)
    result = CheckResult("failed", retryable=True)
    assert check_schedule(
        result, 0, max_attempts=3, now=now,
    ) == (1, now + timedelta(hours=1))
    assert check_schedule(
        result, 1, max_attempts=3, now=now,
    ) == (2, now + timedelta(hours=2))
    assert check_schedule(
        result, 2, max_attempts=3, now=now,
    ) == (3, None)


@pytest.mark.parametrize("status", ["blocked", "unsupported", "failed"])
def test_terminal_result_is_paused(status):
    assert check_schedule(
        CheckResult(status), 0, max_attempts=3, now=datetime.now(UTC),
    ) == (1, None)
