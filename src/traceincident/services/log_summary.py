from collections.abc import Iterable

from traceincident.domain.logs import LogEvent, LogLevel, LogSummary


def summarize_events(events: Iterable[LogEvent]) -> LogSummary:
    total_events = 0
    errors_by_service: dict[str, int] = {}
    error_event_ids: list[str] = []

    for event in events:
        total_events += 1
        if event.level not in {LogLevel.ERROR, LogLevel.CRITICAL}:
            continue
        errors_by_service[event.service] = errors_by_service.get(event.service, 0) + 1
        error_event_ids.append(event.event_id)

    return LogSummary(
        total_events=total_events,
        error_count=len(error_event_ids),
        errors_by_service=errors_by_service,
        error_event_ids=tuple(error_event_ids),
    )
