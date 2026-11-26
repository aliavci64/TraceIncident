import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from traceincident.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def payload() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "examples" / "log-summary-request.json"
    return json.loads(path.read_text(encoding="utf-8"))
