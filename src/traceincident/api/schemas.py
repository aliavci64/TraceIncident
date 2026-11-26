from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from traceincident.domain.logs import LogEvent, LogLevel

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class LogEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: NonEmptyText = Field(max_length=128)
    timestamp: AwareDatetime
    service: NonEmptyText = Field(max_length=128)
    level: LogLevel
    event: NonEmptyText = Field(max_length=128)
    message: NonEmptyText = Field(max_length=8192)

    @field_validator("timestamp", mode="before")
    @classmethod
    def require_iso_timestamp(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("timestamp must be an ISO 8601 string")
        try:
            datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("timestamp must be an ISO 8601 string") from None
        return value

    def to_domain(self) -> LogEvent:
        return LogEvent(
            event_id=self.event_id,
            timestamp=self.timestamp,
            service=self.service,
            level=self.level,
            event=self.event,
            message=self.message,
        )


class LogSummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[LogEventRequest] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def require_unique_event_ids(self) -> Self:
        identifiers = [event.event_id for event in self.events]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("event_id values must be unique within a request")
        return self


class LogSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total_events: int
    error_count: int
    errors_by_service: dict[str, int]
    error_event_ids: list[str]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
