from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from traceincident.api.incident_schemas import IncidentCreateRequest
from traceincident.api.report_schemas import ReportResponse
from traceincident.api.schemas import LogSummaryRequest, NonEmptyText
from traceincident.domain.reports import ReportOutcome
from traceincident.reporting.schema import EventId
from traceincident.services.reports import MAX_REPORT_EVENTS


class EvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: NonEmptyText = Field(max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    incident: IncidentCreateRequest
    evidence: LogSummaryRequest
    expected_outcome: ReportOutcome
    required_finding_event_ids: list[EventId] = Field(default_factory=list, max_length=100)
    review_questions: list[NonEmptyText] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def valid_required_evidence(self) -> Self:
        if len(self.evidence.events) > MAX_REPORT_EVENTS:
            raise ValueError(f"A case may contain at most {MAX_REPORT_EVENTS} events")
        required = self.required_finding_event_ids
        if len(required) != len(set(required)):
            raise ValueError("Required finding event IDs must be unique")
        if set(required) - {event.event_id for event in self.evidence.events}:
            raise ValueError("Required finding event IDs must exist in the case evidence")
        return self


class EvaluationCheck(BaseModel):
    name: Literal["generation_succeeded", "expected_outcome", "required_finding_citations"]
    passed: bool
    detail: str


class CaseResult(BaseModel):
    case_id: str
    checks: list[EvaluationCheck]
    review_status: Literal["pending"] = "pending"
    review_questions: list[str]
    report: ReportResponse
    prompt_messages: list[dict[str, str]]
    raw_output: str | None

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)


class EvaluationResult(BaseModel):
    schema_version: Literal["evaluation.v1"] = "evaluation.v1"
    dataset_digest: str
    results: list[CaseResult]

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)
