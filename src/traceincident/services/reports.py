from collections.abc import Sequence
from datetime import UTC, datetime
from time import perf_counter
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import ValidationError

from traceincident.domain.incidents import Page
from traceincident.domain.reports import (
    ChatMessage,
    EvidenceSnapshot,
    Generation,
    GenerationFailure,
    ModelGenerationError,
    ReportContent,
    ReportGenerationError,
    ReportInputError,
    ReportOutcome,
    ReportRun,
    ReportState,
)
from traceincident.reporting.prompts import PROMPT_VERSION, build_messages
from traceincident.reporting.schema import SCHEMA_VERSION, ReportDocument

MAX_REPORT_EVENTS = 100
MAX_PROMPT_BYTES = 16000


class ReportStore(Protocol):
    def load_snapshot(
        self, incident_id: UUID, event_ids: Sequence[str] | None, limit: int
    ) -> EvidenceSnapshot: ...

    def save(self, run: ReportRun) -> None: ...

    def get(self, incident_id: UUID, report_id: UUID) -> ReportRun: ...

    def list_reports(self, incident_id: UUID, limit: int, offset: int) -> Page[ReportRun]: ...


class ReportGenerator(Protocol):
    name: str
    model: str

    def generate(self, messages: Sequence[ChatMessage]) -> Generation: ...


class ReportService:
    def __init__(self, store: ReportStore, generator: ReportGenerator) -> None:
        self.store = store
        self.generator = generator

    def create(self, incident_id: UUID, event_ids: Sequence[str] | None = None) -> ReportRun:
        snapshot = self.store.load_snapshot(incident_id, event_ids, MAX_REPORT_EVENTS)
        messages = build_messages(snapshot) if snapshot.events else ()
        if sum(len(message.content.encode("utf-8")) for message in messages) > MAX_PROMPT_BYTES:
            raise ReportInputError(
                "prompt_limit_exceeded", "Select fewer events or shorten the incident description"
            )

        run_id = uuid4()
        created_at = datetime.now(UTC)
        started = perf_counter()
        generation: Generation | None = None
        document: ReportContent | None = None
        failure: GenerationFailure | None = None

        if not snapshot.events:
            document = ReportContent(
                outcome=ReportOutcome.INSUFFICIENT_EVIDENCE,
                findings=(),
                hypotheses=(),
                missing_evidence=("No log evidence is attached to this incident.",),
                next_steps=("Attach relevant log evidence before requesting an investigation.",),
            )
        else:
            try:
                generation = self.generator.generate(messages)
                try:
                    parsed = ReportDocument.model_validate_json(generation.content)
                except ValidationError as error:
                    raise ModelGenerationError(GenerationFailure.INVALID_REPORT) from error
                allowed_ids = {event.event_id for event in snapshot.events}
                claims = [*parsed.findings, *parsed.hypotheses]
                if any(set(claim.event_ids) - allowed_ids for claim in claims):
                    raise ModelGenerationError(GenerationFailure.UNKNOWN_EVIDENCE)
                document = parsed.to_domain()
            except ModelGenerationError as error:
                failure = error.code

        run = ReportRun(
            id=run_id,
            incident_id=incident_id,
            state=ReportState.FAILED if failure else ReportState.SUCCEEDED,
            created_at=created_at,
            provider=self.generator.name if snapshot.events else "none",
            model=generation.model
            if generation
            else (self.generator.model if snapshot.events else None),
            model_digest=generation.model_digest if generation else None,
            prompt_version=PROMPT_VERSION,
            schema_version=SCHEMA_VERSION,
            prompt_messages=messages,
            snapshot=snapshot,
            document=document,
            raw_output=generation.content if generation else None,
            error_code=failure,
            input_tokens=generation.input_tokens if generation else None,
            output_tokens=generation.output_tokens if generation else None,
            duration_ms=round((perf_counter() - started) * 1000),
        )
        self.store.save(run)
        if failure:
            raise ReportGenerationError(run_id, failure)
        return run

    def get(self, incident_id: UUID, report_id: UUID) -> ReportRun:
        return self.store.get(incident_id, report_id)

    def list_reports(self, incident_id: UUID, limit: int, offset: int) -> Page[ReportRun]:
        return self.store.list_reports(incident_id, limit, offset)
