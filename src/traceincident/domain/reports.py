from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from traceincident.domain.incidents import Incident
from traceincident.domain.logs import LogEvent


class ReportOutcome(StrEnum):
    HYPOTHESES = "hypotheses"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class ReportState(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class GenerationFailure(StrEnum):
    UNAVAILABLE = "model_unavailable"
    TIMEOUT = "model_timeout"
    MODEL_NOT_INSTALLED = "model_not_installed"
    REMOTE_MODEL_BLOCKED = "remote_model_blocked"
    INVALID_RESPONSE = "invalid_model_response"
    INVALID_REPORT = "invalid_report"
    UNKNOWN_EVIDENCE = "unknown_evidence_reference"
    OUTPUT_TRUNCATED = "model_output_truncated"


@dataclass(frozen=True, slots=True)
class Finding:
    statement: str
    event_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Hypothesis:
    statement: str
    event_ids: tuple[str, ...]
    next_check: str


@dataclass(frozen=True, slots=True)
class ReportContent:
    outcome: ReportOutcome
    findings: tuple[Finding, ...]
    hypotheses: tuple[Hypothesis, ...]
    missing_evidence: tuple[str, ...]
    next_steps: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EvidenceSnapshot:
    incident: Incident
    events: tuple[LogEvent, ...]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: str
    content: str


@dataclass(frozen=True, slots=True)
class Generation:
    content: str
    model: str
    model_digest: str
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True, slots=True)
class GenerationDiagnostics:
    raw_output: str | None = None
    model: str | None = None
    model_digest: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class ReportSummary:
    id: UUID
    incident_id: UUID
    state: ReportState
    created_at: datetime
    provider: str
    model: str | None
    outcome: ReportOutcome | None
    evidence_count: int
    error_code: GenerationFailure | None
    prompt_version: str
    schema_version: str


@dataclass(frozen=True, slots=True)
class ReportRun:
    id: UUID
    incident_id: UUID
    state: ReportState
    created_at: datetime
    provider: str
    model: str | None
    model_digest: str | None
    prompt_version: str
    schema_version: str
    prompt_messages: tuple[ChatMessage, ...]
    snapshot: EvidenceSnapshot
    document: ReportContent | None
    raw_output: str | None
    error_code: GenerationFailure | None
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int

    @property
    def outcome(self) -> ReportOutcome | None:
        return self.document.outcome if self.document else None

    @property
    def evidence_count(self) -> int:
        return len(self.snapshot.events)


class ModelGenerationError(Exception):
    def __init__(
        self, code: GenerationFailure, diagnostics: GenerationDiagnostics | None = None
    ) -> None:
        self.code = code
        self.diagnostics = diagnostics
        super().__init__(code.value)


class ReportGenerationError(Exception):
    def __init__(self, run_id: UUID, code: GenerationFailure) -> None:
        self.run_id = run_id
        self.code = code
        super().__init__(code.value)


class ReportInputError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class ReportNotFoundError(Exception):
    pass
