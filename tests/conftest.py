import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.fakes import StubReportGenerator
from traceincident.api.dependencies import get_report_generator
from traceincident.config import Settings
from traceincident.main import create_app
from traceincident.storage.database import create_database_engine

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    original = socket.socket.connect

    def guarded_connect(connection: socket.socket, address: Any) -> None:
        if connection.family in {socket.AF_INET, socket.AF_INET6}:
            raise AssertionError("Network connections are forbidden in the default test suite")
        original(connection, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture
def generator() -> StubReportGenerator:
    return StubReportGenerator()


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'database' / 'test.db'}"


@pytest.fixture
def database_engine(database_url: str) -> Iterator[Engine]:
    engine = create_database_engine(database_url)
    config = Config(str(ROOT / "alembic.ini"))
    try:
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def client(
    database_engine: Engine, database_url: str, generator: StubReportGenerator
) -> Iterator[TestClient]:
    app = create_app(Settings(database_url=database_url))
    app.dependency_overrides[get_report_generator] = lambda: generator
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def payload() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "examples" / "log-summary-request.json"
    return json.loads(path.read_text(encoding="utf-8"))
