from copy import deepcopy
from datetime import UTC, datetime

import pytest

from traceincident.domain.logs import LogEvent, LogLevel
from traceincident.services.log_summary import summarize_events


def make_event(identifier: str, service: str, level: LogLevel) -> LogEvent:
    return LogEvent(
        event_id=identifier,
        timestamp=datetime(2026, 11, 26, 11, 5, tzinfo=UTC),
        service=service,
        level=level,
        event="synthetic_event",
        message="Synthetic test event.",
    )


def test_summary_preserves_error_evidence_and_groups_services() -> None:
    events = [
        make_event("E1", "checkout", LogLevel.INFO),
        make_event("E2", "payment", LogLevel.ERROR),
        make_event("E3", "inventory", LogLevel.WARN),
        make_event("E4", "checkout", LogLevel.ERROR),
        make_event("E5", "payment", LogLevel.CRITICAL),
    ]
    original = deepcopy(events)

    summary = summarize_events(events)

    assert summary.total_events == 5
    assert summary.error_count == 3
    assert summary.errors_by_service == {"payment": 2, "checkout": 1}
    assert summary.error_event_ids == ("E2", "E4", "E5")
    assert events == original


@pytest.mark.parametrize(
    ("level", "expected_errors"),
    [
        (LogLevel.DEBUG, 0),
        (LogLevel.INFO, 0),
        (LogLevel.WARN, 0),
        (LogLevel.ERROR, 1),
        (LogLevel.CRITICAL, 1),
    ],
)
def test_severity_policy(level: LogLevel, expected_errors: int) -> None:
    summary = summarize_events([make_event("E1", "payment", level)])

    assert summary.total_events == 1
    assert summary.error_count == expected_errors


def test_empty_input_has_empty_summary() -> None:
    summary = summarize_events([])

    assert summary.total_events == 0
    assert summary.error_count == 0
    assert summary.errors_by_service == {}
    assert summary.error_event_ids == ()


def test_summary_accepts_a_single_pass_source() -> None:
    events = iter(
        [
            make_event("E1", "payment", LogLevel.ERROR),
            make_event("E2", "checkout", LogLevel.INFO),
        ]
    )

    summary = summarize_events(events)

    assert summary.total_events == 2
    assert summary.error_event_ids == ("E1",)
