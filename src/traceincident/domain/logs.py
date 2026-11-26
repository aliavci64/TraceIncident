from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True, slots=True)
class LogEvent:
    event_id: str
    timestamp: datetime
    service: str
    level: LogLevel
    event: str
    message: str


@dataclass(frozen=True, slots=True)
class LogSummary:
    total_events: int
    error_count: int
    errors_by_service: dict[str, int]
    error_event_ids: tuple[str, ...]
