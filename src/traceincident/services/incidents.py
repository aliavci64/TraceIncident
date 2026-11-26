from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from traceincident.domain.incidents import Incident, IncidentNotFoundError, Page
from traceincident.domain.logs import LogEvent, LogSummary
from traceincident.services.log_summary import summarize_events


class IncidentStore(Protocol):
    def create(self, incident: Incident) -> None: ...

    def get(self, incident_id: UUID) -> Incident | None: ...

    def list_incidents(self, limit: int, offset: int) -> Page[Incident]: ...

    def append_logs(self, incident_id: UUID, events: Sequence[LogEvent]) -> None: ...

    def list_logs(self, incident_id: UUID, limit: int, offset: int) -> Page[LogEvent]: ...

    def iter_logs(self, incident_id: UUID) -> Iterable[LogEvent]: ...


class IncidentService:
    def __init__(self, store: IncidentStore) -> None:
        self.store = store

    def create(self, title: str, description: str) -> Incident:
        incident = Incident(
            id=uuid4(),
            title=title,
            description=description,
            created_at=datetime.now(UTC),
        )
        self.store.create(incident)
        return incident

    def get(self, incident_id: UUID) -> Incident:
        incident = self.store.get(incident_id)
        if incident is None:
            raise IncidentNotFoundError(incident_id)
        return incident

    def list_incidents(self, limit: int, offset: int) -> Page[Incident]:
        return self.store.list_incidents(limit, offset)

    def append_logs(self, incident_id: UUID, events: Sequence[LogEvent]) -> int:
        self.get(incident_id)
        self.store.append_logs(incident_id, events)
        return len(events)

    def list_logs(self, incident_id: UUID, limit: int, offset: int) -> Page[LogEvent]:
        self.get(incident_id)
        return self.store.list_logs(incident_id, limit, offset)

    def summarize(self, incident_id: UUID) -> LogSummary:
        self.get(incident_id)
        return summarize_events(self.store.iter_logs(incident_id))
