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
    review_status: Literal["pending", "accepted", "rejected"] = "pending"
    review_notes: str = ""
    review_questions: list[str]
    report: ReportResponse
    prompt_messages: list[dict[str, str]]
    raw_output: str | None

    @model_validator(mode="after")
    def review_has_reason(self) -> Self:
        if self.review_status != "pending" and not self.review_notes.strip():
            raise ValueError("A completed review requires notes")
        if self.review_status == "accepted" and self.report.state != "succeeded":
            raise ValueError("A failed generation cannot be accepted as a report")
        return self

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)


class EvaluationResult(BaseModel):
    schema_version: Literal["evaluation.v1", "evaluation.v2"] = "evaluation.v2"
    dataset_digest: str
    status: Literal["running", "completed"] = "completed"
    total_cases: int | None = Field(default=None, ge=1)
    results: list[CaseResult]

    @property
    def passed(self) -> bool:
        return (
            self.status == "completed"
            and bool(self.results)
            and (self.total_cases is None or len(self.results) == self.total_cases)
            and all(result.passed for result in self.results)
        )

    @property
    def accepted(self) -> bool:
        return self.passed and all(result.review_status == "accepted" for result in self.results)
