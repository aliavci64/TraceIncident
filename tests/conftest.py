import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from traceincident.config import Settings
from traceincident.main import create_app
from traceincident.storage.database import create_database_engine

ROOT = Path(__file__).resolve().parents[1]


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
def client(database_engine: Engine, database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(database_url=database_url))) as test_client:
        yield test_client


@pytest.fixture
def payload() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "examples" / "log-summary-request.json"
    return json.loads(path.read_text(encoding="utf-8"))
