from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from traceincident.domain.incidents import EvidenceConflictError, Incident
from traceincident.domain.logs import LogEvent, LogLevel
from traceincident.domain.storage import StorageBusyError
from traceincident.services.incidents import IncidentService
from traceincident.storage.incidents import SqlAlchemyIncidentStore
from traceincident.storage.models import IncidentRecord


@pytest.mark.parametrize("overlap", [False, True])
def test_concurrent_evidence_batches_are_retried_atomically(
    database_engine: Engine, overlap: bool
) -> None:
    with Session(database_engine) as session:
        incident = IncidentService(SqlAlchemyIncidentStore(session)).create("Concurrent writes", "")
    barrier = Barrier(2, timeout=5)

    class SynchronizedStore(SqlAlchemyIncidentStore):
        def get(self, incident_id: UUID) -> Incident | None:
            result = super().get(incident_id)
            barrier.wait()
            return result

    def append(index: int) -> str:
        events = [
            LogEvent(identifier, datetime.now(UTC), "probe", LogLevel.INFO, "probe", "Synthetic.")
            for identifier in (["SHARED", f"E{index}"] if overlap else [f"E{index}"])
        ]
        with Session(database_engine) as session:
            service = IncidentService(SynchronizedStore(session))
            try:
                service.append_logs(incident.id, events)
            except EvidenceConflictError:
                return "conflict"
            return "saved"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(append, [1, 2]))
    assert sorted(results) == (["conflict", "saved"] if overlap else ["saved", "saved"])
    with Session(database_engine) as session:
        events = SqlAlchemyIncidentStore(session).list_logs(incident.id, 100, 0).items
    assert len(events) == 2
    assert len({event.event_id for event in events}) == 2


def test_persistent_write_lock_returns_busy_and_session_recovers(database_engine: Engine) -> None:
    with Session(database_engine) as session:
        store = SqlAlchemyIncidentStore(session)
        incident = IncidentService(store).create("Locked database", "")
        with Session(database_engine) as writer:
            writer.add(
                IncidentRecord(
                    id=UUID(int=1),
                    title="Lock holder",
                    description="",
                    created_at=datetime.now(UTC),
                )
            )
            writer.flush()
            session.connection().exec_driver_sql("PRAGMA busy_timeout=1")
            event = LogEvent("E1", datetime.now(UTC), "probe", LogLevel.INFO, "probe", "Synthetic.")
            with pytest.raises(StorageBusyError):
                store.append_logs(incident.id, [event])
            writer.rollback()
        store.append_logs(incident.id, [event])
        assert store.list_logs(incident.id, 100, 0).total == 1


def test_database_busy_has_retryable_api_response(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(*_args: object) -> None:
        raise StorageBusyError("Database is busy; retry the request")

    monkeypatch.setattr(SqlAlchemyIncidentStore, "create", busy)
    response = client.post("/api/v1/incidents", json={"title": "Synthetic"})
    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"
    assert response.json()["detail"]["code"] == "database_busy"
