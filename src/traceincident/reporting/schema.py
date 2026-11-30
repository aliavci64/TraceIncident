from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from traceincident.domain.reports import Finding, Hypothesis, ReportContent, ReportOutcome

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
EventId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
SCHEMA_VERSION = "report.v1"


class FindingDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    statement: Text
    event_ids: list[EventId] = Field(min_length=1, max_length=100)

    @field_validator("event_ids")
    @classmethod
    def unique_references(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Evidence references must be unique")
        return value


class HypothesisDocument(FindingDocument):
    next_check: Text


class ReportDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    outcome: ReportOutcome
    findings: list[FindingDocument] = Field(max_length=8)
    hypotheses: list[HypothesisDocument] = Field(max_length=3)
    missing_evidence: list[Text] = Field(min_length=1, max_length=8)
    next_steps: list[Text] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def consistent_outcome(self) -> Self:
        if self.outcome == ReportOutcome.HYPOTHESES and not (self.findings and self.hypotheses):
            raise ValueError("Hypotheses require findings and at least one hypothesis")
        if self.outcome == ReportOutcome.INSUFFICIENT_EVIDENCE and self.hypotheses:
            raise ValueError("Insufficient-evidence reports cannot contain hypotheses")
        return self

    def to_domain(self) -> ReportContent:
        return ReportContent(
            outcome=self.outcome,
            findings=tuple(
                Finding(item.statement, tuple(item.event_ids)) for item in self.findings
            ),
            hypotheses=tuple(
                Hypothesis(item.statement, tuple(item.event_ids), item.next_check)
                for item in self.hypotheses
            ),
            missing_evidence=tuple(self.missing_evidence),
            next_steps=tuple(self.next_steps),
        )
