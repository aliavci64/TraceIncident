from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from traceincident.config import Settings
from traceincident.main import create_app


def create_incident(client: TestClient, title: str = "Payment timeouts") -> str:
    response = client.post(
        "/api/v1/incidents",
        json={"title": title, "description": "Synthetic incident."},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_create_and_get_incident(client: TestClient) -> None:
    response = client.post(
        "/api/v1/incidents",
        json={"title": " Payment timeouts ", "description": " Provider requests timed out. "},
    )
    assert response.status_code == 201
    incident = response.json()
    assert str(UUID(incident["id"])) == incident["id"]
    assert incident["title"] == "Payment timeouts"
    assert incident["description"] == "Provider requests timed out."
    assert datetime.fromisoformat(incident["created_at"]).utcoffset() is not None
    assert response.headers["location"] == f"/api/v1/incidents/{incident['id']}"

    fetched = client.get(response.headers["location"])
    assert fetched.status_code == 200
    assert fetched.json() == incident


def test_description_defaults_to_empty(client: TestClient) -> None:
    response = client.post("/api/v1/incidents", json={"title": "Payment timeouts"})
    assert response.status_code == 201
    assert response.json()["description"] == ""


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": "   "},
        {"title": "x" * 201},
        {"title": 123},
        {"title": "Incident", "description": "x" * 10001},
        {"title": "Incident", "description": None},
        {"title": "Incident", "extra": "unknown"},
    ],
)
def test_invalid_incident_is_not_stored(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/api/v1/incidents", json=body).status_code == 422
    assert client.get("/api/v1/incidents").json()["total"] == 0


def test_incident_pagination(client: TestClient) -> None:
    first = create_incident(client, "First")
    second = create_incident(client, "Second")

    response = client.get("/api/v1/incidents", params={"limit": 1, "offset": 1})

    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert response.json()["limit"] == 1
    assert response.json()["offset"] == 1
    assert [item["id"] for item in response.json()["items"]] == [first]
    assert client.get("/api/v1/incidents", params={"limit": 1}).json()["items"][0]["id"] == second
    assert client.get("/api/v1/incidents", params={"offset": 2}).json()["items"] == []


@pytest.mark.parametrize("resource", ["", "/logs"])
@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_invalid_pagination(client: TestClient, resource: str, params: dict[str, int]) -> None:
    incident_id = create_incident(client)
    path = "/api/v1/incidents" if not resource else f"/api/v1/incidents/{incident_id}/logs"
    assert client.get(path, params=params).status_code == 422


@pytest.mark.parametrize("resource", ["", "/logs", "/summary"])
def test_missing_incident(client: TestClient, resource: str) -> None:
    response = client.get(f"/api/v1/incidents/{uuid4()}{resource}")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "incident_not_found"


def test_append_to_missing_incident(client: TestClient, payload: dict[str, Any]) -> None:
    response = client.post(f"/api/v1/incidents/{uuid4()}/logs", json=payload)
    assert response.status_code == 404


def test_invalid_incident_id(client: TestClient) -> None:
    assert client.get("/api/v1/incidents/not-a-uuid").status_code == 422


def test_persisted_logs_and_summary(client: TestClient, payload: dict[str, Any]) -> None:
    incident_id = create_incident(client)
    base = f"/api/v1/incidents/{incident_id}"

    added = client.post(base + "/logs", json=payload)
    assert added.status_code == 201
    assert added.json() == {"added_count": 6}

    logs = client.get(base + "/logs", params={"limit": 2, "offset": 2})
    assert logs.status_code == 200
    assert logs.json()["total"] == 6
    assert [item["event_id"] for item in logs.json()["items"]] == ["E003", "E004"]

    summary = client.get(base + "/summary")
    assert summary.status_code == 200
    assert summary.json() == client.post("/api/v1/logs/summary", json=payload).json()


def test_empty_incident_summary(client: TestClient) -> None:
    incident_id = create_incident(client)
    assert client.get(f"/api/v1/incidents/{incident_id}/summary").json() == {
        "total_events": 0,
        "error_count": 0,
        "errors_by_service": {},
        "error_event_ids": [],
    }
    assert client.get(f"/api/v1/incidents/{incident_id}/logs").json()["total"] == 0


def test_evidence_is_isolated_between_incidents(
    client: TestClient, payload: dict[str, Any]
) -> None:
    first = create_incident(client)
    second = create_incident(client)
    assert client.post(f"/api/v1/incidents/{first}/logs", json=payload).status_code == 201
    assert client.get(f"/api/v1/incidents/{second}/logs").json()["total"] == 0
    assert client.get(f"/api/v1/incidents/{second}/summary").json()["error_count"] == 0
    assert client.post(f"/api/v1/incidents/{second}/logs", json=payload).status_code == 201


def test_conflicting_batch_is_atomic_and_does_not_block_later_writes(
    client: TestClient, payload: dict[str, Any]
) -> None:
    incident_id = create_incident(client)
    base = f"/api/v1/incidents/{incident_id}"
    original = payload["events"][2]
    new_event = payload["events"][0]
    assert client.post(base + "/logs", json={"events": [original]}).status_code == 201

    conflict = client.post(base + "/logs", json={"events": [new_event, original]})

    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "duplicate_event_ids"
    assert conflict.json()["detail"]["event_ids"] == ["E003"]
    stored = client.get(base + "/logs").json()
    assert stored["total"] == 1
    assert [item["event_id"] for item in stored["items"]] == ["E003"]
    assert client.post(base + "/logs", json={"events": [new_event]}).status_code == 201
    assert client.get(base + "/logs").json()["total"] == 2


def test_duplicate_ids_within_request_are_rejected(
    client: TestClient, payload: dict[str, Any]
) -> None:
    incident_id = create_incident(client)
    event = payload["events"][0]
    path = f"/api/v1/incidents/{incident_id}/logs"
    assert client.post(path, json={"events": [event, event]}).status_code == 422
    assert client.get(path).json()["total"] == 0


def test_log_order_is_ingestion_order_across_batches(
    client: TestClient, payload: dict[str, Any]
) -> None:
    incident_id = create_incident(client)
    path = f"/api/v1/incidents/{incident_id}/logs"
    first = {**payload["events"][0], "timestamp": "2026-11-27T12:00:00Z"}
    second = {**payload["events"][1], "timestamp": "2026-11-27T10:00:00Z"}
    assert client.post(path, json={"events": [first]}).status_code == 201
    assert client.post(path, json={"events": [second]}).status_code == 201

    result = client.get(path).json()
    assert [item["event_id"] for item in result["items"]] == ["E001", "E002"]


def test_timestamps_round_trip_as_utc(client: TestClient, payload: dict[str, Any]) -> None:
    incident_id = create_incident(client)
    event = {**payload["events"][0], "timestamp": "2026-11-27T14:05:00+03:00"}
    path = f"/api/v1/incidents/{incident_id}/logs"
    assert client.post(path, json={"events": [event]}).status_code == 201

    stored = datetime.fromisoformat(client.get(path).json()["items"][0]["timestamp"])
    assert stored == datetime(2026, 11, 27, 11, 5, tzinfo=UTC)
    assert stored.tzinfo == UTC


def test_data_survives_application_restart(
    client: TestClient, payload: dict[str, Any], database_url: str
) -> None:
    incident_id = create_incident(client)
    assert client.post(f"/api/v1/incidents/{incident_id}/logs", json=payload).status_code == 201

    with TestClient(create_app(Settings(database_url=database_url))) as restarted:
        assert restarted.get(f"/api/v1/incidents/{incident_id}").status_code == 200
        assert restarted.get(f"/api/v1/incidents/{incident_id}/summary").json()["error_count"] == 3
        assert restarted.get(f"/api/v1/incidents/{incident_id}/logs").json()["total"] == 6
