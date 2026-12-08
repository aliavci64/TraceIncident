from collections.abc import Iterator, Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from traceincident.domain.incidents import EvidenceConflictError, Incident, Page
from traceincident.domain.logs import LogEvent, LogLevel
from traceincident.storage.models import IncidentRecord, LogRecord
from traceincident.storage.transactions import commit_write


def incident_from_record(record: IncidentRecord) -> Incident:
    return Incident(
        id=record.id,
        title=record.title,
        description=record.description,
        created_at=record.created_at,
    )


def log_from_record(record: LogRecord) -> LogEvent:
    return LogEvent(
        event_id=record.event_id,
        timestamp=record.timestamp,
        service=record.service,
        level=LogLevel(record.level),
        event=record.event,
        message=record.message,
    )


class SqlAlchemyIncidentStore:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, incident: Incident) -> None:
        def insert() -> None:
            self.session.add(
                IncidentRecord(
                    id=incident.id,
                    title=incident.title,
                    description=incident.description,
                    created_at=incident.created_at,
                )
            )

        commit_write(self.session, insert)

    def get(self, incident_id: UUID) -> Incident | None:
        record = self.session.get(IncidentRecord, incident_id)
        return incident_from_record(record) if record is not None else None

    def list_incidents(self, limit: int, offset: int) -> Page[Incident]:
        total = self.session.scalar(select(func.count()).select_from(IncidentRecord))
        records = self.session.scalars(
            select(IncidentRecord)
            .order_by(IncidentRecord.created_at.desc(), IncidentRecord.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return Page(
            items=[incident_from_record(record) for record in records],
            total=total or 0,
            limit=limit,
            offset=offset,
        )

    def append_logs(self, incident_id: UUID, events: Sequence[LogEvent]) -> None:
        def insert() -> None:
            self.session.add_all(
                [
                    LogRecord(
                        incident_id=incident_id,
                        event_id=event.event_id,
                        timestamp=event.timestamp,
                        service=event.service,
                        level=event.level.value,
                        event=event.event,
                        message=event.message,
                    )
                    for event in events
                ]
            )

        try:
            commit_write(self.session, insert)
        except IntegrityError:
            existing = tuple(
                sorted(
                    self.session.scalars(
                        select(LogRecord.event_id).where(
                            LogRecord.incident_id == incident_id,
                            LogRecord.event_id.in_([event.event_id for event in events]),
                        )
                    )
                )
            )
            if existing:
                raise EvidenceConflictError(existing) from None
            raise

    def list_logs(self, incident_id: UUID, limit: int, offset: int) -> Page[LogEvent]:
        total = self.session.scalar(
            select(func.count()).select_from(LogRecord).where(LogRecord.incident_id == incident_id)
        )
        records = self.session.scalars(
            select(LogRecord)
            .where(LogRecord.incident_id == incident_id)
            .order_by(LogRecord.id)
            .limit(limit)
            .offset(offset)
        )
        return Page(
            items=[log_from_record(record) for record in records],
            total=total or 0,
            limit=limit,
            offset=offset,
        )

    def iter_logs(self, incident_id: UUID) -> Iterator[LogEvent]:
        records = self.session.scalars(
            select(LogRecord)
            .where(LogRecord.incident_id == incident_id)
            .order_by(LogRecord.id)
            .execution_options(yield_per=1000)
        )
        for record in records:
            yield log_from_record(record)
