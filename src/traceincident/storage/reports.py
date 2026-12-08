from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from traceincident.domain.incidents import Incident, IncidentNotFoundError, Page
from traceincident.domain.logs import LogEvent, LogLevel
from traceincident.domain.reports import (
    ChatMessage,
    EvidenceSnapshot,
    GenerationFailure,
    ReportInputError,
    ReportNotFoundError,
    ReportOutcome,
    ReportRun,
    ReportState,
    ReportSummary,
)
from traceincident.reporting.prompts import snapshot_to_json
from traceincident.reporting.schema import ReportDocument
from traceincident.storage.incidents import SqlAlchemyIncidentStore, log_from_record
from traceincident.storage.models import LogRecord, ReportRecord
from traceincident.storage.transactions import commit_write


def snapshot_from_json(value: dict[str, Any]) -> EvidenceSnapshot:
    incident = value["incident"]
    return EvidenceSnapshot(
        incident=Incident(
            id=UUID(incident["id"]),
            title=incident["title"],
            description=incident["description"],
            created_at=datetime.fromisoformat(incident["created_at"]),
        ),
        events=tuple(
            LogEvent(
                event_id=event["event_id"],
                timestamp=datetime.fromisoformat(event["timestamp"]),
                service=event["service"],
                level=LogLevel(event["level"]),
                event=event["event"],
                message=event["message"],
            )
            for event in value["events"]
        ),
    )


def report_from_record(record: ReportRecord) -> ReportRun:
    return ReportRun(
        id=record.id,
        incident_id=record.incident_id,
        state=ReportState(record.state),
        created_at=record.created_at,
        provider=record.provider,
        model=record.model,
        model_digest=record.model_digest,
        prompt_version=record.prompt_version,
        schema_version=record.schema_version,
        prompt_messages=tuple(ChatMessage(**message) for message in record.prompt_messages),
        snapshot=snapshot_from_json(record.snapshot),
        document=ReportDocument.model_validate(record.document).to_domain()
        if record.document
        else None,
        raw_output=record.raw_output,
        error_code=GenerationFailure(record.error_code) if record.error_code else None,
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        duration_ms=record.duration_ms,
    )


class SqlAlchemyReportStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def load_snapshot(
        self, incident_id: UUID, event_ids: Sequence[str] | None, limit: int
    ) -> EvidenceSnapshot:
        with self.sessions() as session:
            incident = SqlAlchemyIncidentStore(session).get(incident_id)
            if incident is None:
                raise IncidentNotFoundError(incident_id)
            query = (
                select(LogRecord).where(LogRecord.incident_id == incident_id).order_by(LogRecord.id)
            )
            if event_ids is not None:
                query = query.where(LogRecord.event_id.in_(event_ids))
            records = list(session.scalars(query.limit(limit + 1)))
            if len(records) > limit:
                raise ReportInputError(
                    "evidence_limit_exceeded", f"Select at most {limit} events for a report"
                )
            if event_ids is not None and set(event_ids) - {record.event_id for record in records}:
                raise ReportInputError(
                    "unknown_event_ids", "Some selected events are not in this incident"
                )
            return EvidenceSnapshot(incident, tuple(log_from_record(record) for record in records))

    def save(self, run: ReportRun) -> None:
        with self.sessions() as session:

            def insert() -> None:
                session.add(
                    ReportRecord(
                        id=run.id,
                        incident_id=run.incident_id,
                        state=run.state.value,
                        created_at=run.created_at,
                        provider=run.provider,
                        model=run.model,
                        model_digest=run.model_digest,
                        prompt_version=run.prompt_version,
                        schema_version=run.schema_version,
                        prompt_messages=[asdict(message) for message in run.prompt_messages],
                        snapshot=snapshot_to_json(run.snapshot),
                        document=asdict(run.document) if run.document else None,
                        raw_output=run.raw_output,
                        error_code=run.error_code.value if run.error_code else None,
                        input_tokens=run.input_tokens,
                        output_tokens=run.output_tokens,
                        duration_ms=run.duration_ms,
                    )
                )

            commit_write(session, insert)

    def get(self, incident_id: UUID, report_id: UUID) -> ReportRun:
        with self.sessions() as session:
            if SqlAlchemyIncidentStore(session).get(incident_id) is None:
                raise IncidentNotFoundError(incident_id)
            record = session.scalar(
                select(ReportRecord).where(
                    ReportRecord.id == report_id, ReportRecord.incident_id == incident_id
                )
            )
            if record is None:
                raise ReportNotFoundError("Report not found")
            return report_from_record(record)

    def list_reports(self, incident_id: UUID, limit: int, offset: int) -> Page[ReportSummary]:
        with self.sessions() as session:
            if SqlAlchemyIncidentStore(session).get(incident_id) is None:
                raise IncidentNotFoundError(incident_id)
            total = session.scalar(
                select(func.count())
                .select_from(ReportRecord)
                .where(ReportRecord.incident_id == incident_id)
            )
            records = session.execute(
                select(
                    ReportRecord.id,
                    ReportRecord.incident_id,
                    ReportRecord.state,
                    ReportRecord.created_at,
                    ReportRecord.provider,
                    ReportRecord.model,
                    ReportRecord.document["outcome"].as_string().label("outcome"),
                    func.json_array_length(ReportRecord.snapshot, "$.events").label(
                        "evidence_count"
                    ),
                    ReportRecord.error_code,
                    ReportRecord.prompt_version,
                    ReportRecord.schema_version,
                )
                .where(ReportRecord.incident_id == incident_id)
                .order_by(ReportRecord.created_at.desc(), ReportRecord.id.desc())
                .limit(limit)
                .offset(offset)
            )
            return Page(
                items=[
                    ReportSummary(
                        **{
                            **row._mapping,
                            "state": ReportState(row.state),
                            "outcome": ReportOutcome(row.outcome) if row.outcome else None,
                            "error_code": GenerationFailure(row.error_code)
                            if row.error_code
                            else None,
                        }
                    )
                    for row in records
                ],
                total=total or 0,
                limit=limit,
                offset=offset,
            )
