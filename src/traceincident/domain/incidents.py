from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Incident:
    id: UUID
    title: str
    description: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: list[T]
    total: int
    limit: int
    offset: int


class IncidentNotFoundError(Exception):
    def __init__(self, incident_id: UUID) -> None:
        self.incident_id = incident_id
        super().__init__(f"Incident {incident_id} not found")


class EvidenceConflictError(Exception):
    def __init__(self, event_ids: tuple[str, ...]) -> None:
        self.event_ids = event_ids
        super().__init__("Evidence IDs already exist in this incident")
