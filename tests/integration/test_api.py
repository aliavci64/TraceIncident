from typing import Any

import pytest
from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_summary_endpoint(client: TestClient, payload: dict[str, Any]) -> None:
    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 200
    assert response.json() == {
        "total_events": 6,
        "error_count": 3,
        "errors_by_service": {"payment": 2, "checkout": 1},
        "error_event_ids": ["E003", "E004", "E005"],
    }


def test_no_error_events(client: TestClient, payload: dict[str, Any]) -> None:
    payload["events"] = [payload["events"][0], payload["events"][1]]

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 200
    assert response.json() == {
        "total_events": 2,
        "error_count": 0,
        "errors_by_service": {},
        "error_event_ids": [],
    }


@pytest.mark.parametrize("body", [{}, {"events": []}, {"events": None}, {"events": "logs"}])
def test_invalid_request_shape(client: TestClient, body: Any) -> None:
    response = client.post("/api/v1/logs/summary", json=body)

    assert response.status_code == 422


@pytest.mark.parametrize("field", ["event_id", "timestamp", "service", "level", "event", "message"])
def test_missing_event_field(client: TestClient, payload: dict[str, Any], field: str) -> None:
    del payload["events"][0][field]

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "events", 0, field]


@pytest.mark.parametrize("field", ["event_id", "service", "event", "message"])
@pytest.mark.parametrize("value", ["   ", 123])
def test_invalid_text_field(
    client: TestClient, payload: dict[str, Any], field: str, value: Any
) -> None:
    payload["events"][0][field] = value

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "timestamp",
    ["yesterday", "2026-11-26T11:05:00", "1760000000", 1760000000, None],
)
def test_invalid_timestamp(client: TestClient, payload: dict[str, Any], timestamp: Any) -> None:
    payload["events"][0]["timestamp"] = timestamp

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 422


def test_explicit_timezone_offset_is_accepted(client: TestClient, payload: dict[str, Any]) -> None:
    payload["events"][0]["timestamp"] = "2026-11-26T14:05:00+03:00"

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 200


def test_unknown_severity_is_rejected(client: TestClient, payload: dict[str, Any]) -> None:
    payload["events"][0]["level"] = "error"

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize("location", ["request", "event"])
def test_unknown_fields_are_rejected(
    client: TestClient, payload: dict[str, Any], location: str
) -> None:
    target = payload if location == "request" else payload["events"][0]
    target["unexpected"] = "value"

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize("duplicate", ["E001", " E001 "])
def test_duplicate_evidence_ids_are_rejected(
    client: TestClient, payload: dict[str, Any], duplicate: str
) -> None:
    payload["events"][1]["event_id"] = duplicate

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize(("count", "expected_status"), [(1000, 200), (1001, 422)])
def test_batch_size_limit(
    client: TestClient, payload: dict[str, Any], count: int, expected_status: int
) -> None:
    event = payload["events"][0]
    payload["events"] = [{**event, "event_id": f"E{index}"} for index in range(count)]

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == expected_status


@pytest.mark.parametrize(
    ("field", "length"),
    [("event_id", 129), ("service", 129), ("event", 129), ("message", 8193)],
)
def test_field_length_limit(
    client: TestClient, payload: dict[str, Any], field: str, length: int
) -> None:
    payload["events"][0][field] = "x" * length

    response = client.post("/api/v1/logs/summary", json=payload)

    assert response.status_code == 422


def test_invalid_json(client: TestClient) -> None:
    response = client.post(
        "/api/v1/logs/summary",
        content="{invalid",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422


def test_separate_requests_do_not_share_state(client: TestClient, payload: dict[str, Any]) -> None:
    first = client.post("/api/v1/logs/summary", json=payload)
    payload["events"] = [payload["events"][0]]
    second = client.post("/api/v1/logs/summary", json=payload)

    assert first.json()["error_count"] == 3
    assert second.json()["error_count"] == 0
    assert second.json()["error_event_ids"] == []


def test_openapi_documents_endpoints(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()

    assert "/health" in schema["paths"]
    assert "/api/v1/logs/summary" in schema["paths"]
    assert "422" in schema["paths"]["/api/v1/logs/summary"]["post"]["responses"]
