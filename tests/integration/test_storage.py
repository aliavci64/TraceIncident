from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from traceincident.domain.incidents import EvidenceConflictError, Incident
from traceincident.domain.logs import LogEvent, LogLevel
from traceincident.storage.incidents import SqlAlchemyIncidentStore


def test_schema_matches_migrations(database_engine: Engine) -> None:
    config = Config("alembic.ini")
    with database_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.check(config)


def test_upgrade_is_repeatable_and_downgrade_recreates_cleanly(database_engine: Engine) -> None:
    config = Config("alembic.ini")
    with database_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        assert "incidents" not in inspect(connection).get_table_names()
        command.upgrade(config, "head")
        assert {"incidents", "log_events"}.issubset(inspect(connection).get_table_names())


def test_foreign_key_rejects_orphan_evidence(database_engine: Engine) -> None:
    event = LogEvent("E1", datetime.now(UTC), "payment", LogLevel.ERROR, "timeout", "Synthetic.")
    with Session(database_engine) as session:
        store = SqlAlchemyIncidentStore(session)
        with pytest.raises(IntegrityError):
            store.append_logs(uuid4(), [event])

        incident = Incident(uuid4(), "Incident", "", datetime.now(UTC))
        store.create(incident)
        store.append_logs(incident.id, [event])
        assert store.list_logs(incident.id, 20, 0).total == 1


def test_unique_constraint_rolls_back_whole_batch_in_same_session(database_engine: Engine) -> None:
    incident = Incident(uuid4(), "Incident", "", datetime.now(UTC))
    first = LogEvent("E1", datetime.now(UTC), "payment", LogLevel.ERROR, "timeout", "Synthetic.")
    second = LogEvent("E2", datetime.now(UTC), "payment", LogLevel.INFO, "ok", "Synthetic.")
    with Session(database_engine) as session:
        store = SqlAlchemyIncidentStore(session)
        store.create(incident)
        store.append_logs(incident.id, [first])

        with pytest.raises(EvidenceConflictError):
            store.append_logs(incident.id, [second, first])
        assert store.list_logs(incident.id, 20, 0).total == 1

        store.append_logs(incident.id, [second])
        assert store.list_logs(incident.id, 20, 0).total == 2
