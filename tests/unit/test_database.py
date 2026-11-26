from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy.dialects.sqlite import dialect

from traceincident.config import Settings
from traceincident.storage.database import create_database_engine
from traceincident.storage.models import Base, UTCDateTime


def test_settings_reads_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRACEINCIDENT_DATABASE_URL", "sqlite:///:memory:")
    assert Settings.from_env().database_url == "sqlite:///:memory:"


def test_settings_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRACEINCIDENT_DATABASE_URL", raising=False)
    assert Settings.from_env().database_url == "sqlite:///./data/traceincident.db"


def test_non_sqlite_backend_is_rejected() -> None:
    with pytest.raises(ValueError, match="Only SQLite"):
        create_database_engine("postgresql://localhost/database")


def test_in_memory_database() -> None:
    engine = create_database_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    finally:
        engine.dispose()


def test_storage_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="Timezone-aware"):
        UTCDateTime().process_bind_param(datetime(2026, 11, 27), dialect())


def test_timestamp_type_handles_null_and_timezone_offsets() -> None:
    timestamp_type = UTCDateTime()
    assert timestamp_type.process_bind_param(None, dialect()) is None
    assert timestamp_type.process_result_value(None, dialect()) is None
    offset = timezone(timedelta(hours=3))
    original = datetime(2026, 11, 27, 14, 5, tzinfo=offset)
    expected = datetime(2026, 11, 27, 11, 5, tzinfo=UTC)
    assert timestamp_type.process_bind_param(original, dialect()) == expected
    assert timestamp_type.process_result_value(original, dialect()) == expected
