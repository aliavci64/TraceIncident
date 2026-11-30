from datetime import UTC, datetime
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from traceincident.domain.incidents import Incident
from traceincident.domain.logs import LogEvent, LogLevel
from traceincident.storage.incidents import SqlAlchemyIncidentStore


def test_report_migration_preserves_existing_incidents_and_logs(database_engine: Engine) -> None:
    config = Config("alembic.ini")
    with database_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0001_incidents")

    incident = Incident(uuid4(), "Existing incident", "", datetime.now(UTC))
    event = LogEvent("E003", datetime.now(UTC), "payment", LogLevel.ERROR, "timeout", "Synthetic.")
    with Session(database_engine) as session:
        store = SqlAlchemyIncidentStore(session)
        store.create(incident)
        store.append_logs(incident.id, [event])

    with database_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        assert "reports" in inspect(connection).get_table_names()

    with Session(database_engine) as session:
        store = SqlAlchemyIncidentStore(session)
        assert store.get(incident.id) == incident
        assert tuple(store.iter_logs(incident.id)) == (event,)
