from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from traceincident.api.schemas import NonEmptyText
from traceincident.domain.logs import LogLevel


class IncidentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: NonEmptyText = Field(max_length=200)
    description: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(
        default="", max_length=10000
    )


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str
    created_at: AwareDatetime


class LogEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    timestamp: AwareDatetime
    service: str
    level: LogLevel
    event: str
    message: str


class PageResponse[T](BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[T]
    total: int
    limit: int
    offset: int


class LogsAddedResponse(BaseModel):
    added_count: int
