from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from traceincident.api.incident_schemas import IncidentResponse, LogEventResponse
from traceincident.domain.reports import GenerationFailure, ReportOutcome, ReportState
from traceincident.reporting.schema import EventId, ReportDocument


class ReportCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_ids: list[EventId] | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_selection(self) -> Self:
        if self.event_ids is not None and len(self.event_ids) != len(set(self.event_ids)):
            raise ValueError("Selected event IDs must be unique")
        return self


class EvidenceSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    incident: IncidentResponse
    events: list[LogEventResponse]


class ReportSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    state: ReportState
    created_at: AwareDatetime
    provider: str
    model: str | None
    outcome: ReportOutcome | None
    evidence_count: int
    error_code: GenerationFailure | None
    prompt_version: str
    schema_version: str


class ReportResponse(ReportSummaryResponse):
    snapshot: EvidenceSnapshotResponse
    document: ReportDocument | None
    model_digest: str | None
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int
