import json
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from tests.fakes import StubReportGenerator
from traceincident.config import Settings
from traceincident.domain.reports import GenerationFailure
from traceincident.main import create_app
from traceincident.storage.models import LogRecord


def incident_with_logs(client: TestClient, payload: dict[str, Any]) -> str:
    created = client.post("/api/v1/incidents", json={"title": "Synthetic payment incident"})
    incident_id = created.json()["id"]
    assert client.post(f"/api/v1/incidents/{incident_id}/logs", json=payload).status_code == 201
    return incident_id


def test_generate_and_retrieve_report(
    client: TestClient, payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    incident_id = incident_with_logs(client, payload)
    response = client.post(f"/api/v1/incidents/{incident_id}/reports")
    assert response.status_code == 201
    report = response.json()
    assert report["state"] == "succeeded"
    assert report["outcome"] == "hypotheses"
    assert report["evidence_count"] == 6
    assert report["provider"] == "test-double"
    assert report["model_digest"] == "0" * 64
    assert report["input_tokens"] == 100
    assert report["output_tokens"] == 80
    assert report["duration_ms"] >= 0
    assert report["document"]["findings"][0]["event_ids"] == ["E003"]
    assert "raw_output" not in report
    assert "prompt_messages" not in report
    assert report["prompt_version"] == "incident-report.v4"
    assert report["schema_version"] == "report.v1"
    assert client.get(response.headers["location"]).json() == report
    assert len(generator.calls) == 1


def test_empty_incident_does_not_call_model(
    client: TestClient, generator: StubReportGenerator
) -> None:
    incident_id = client.post("/api/v1/incidents", json={"title": "No evidence"}).json()["id"]
    response = client.post(f"/api/v1/incidents/{incident_id}/reports", json={})
    assert response.status_code == 201
    report = response.json()
    assert report["state"] == "succeeded"
    assert report["outcome"] == "insufficient_evidence"
    assert report["provider"] == "none"
    assert report["model"] is None
    assert report["evidence_count"] == 0
    assert report["document"]["hypotheses"] == []
    assert generator.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {"event_ids": []},
        {"event_ids": ["E003", "E003"]},
        {"event_ids": ["E003", " E003 "]},
        {"event_ids": [" "]},
        {"event_ids": ["x" * 129]},
        {"event_ids": ["E" + str(index) for index in range(101)]},
        {"unknown": "field"},
    ],
)
def test_invalid_report_request(
    client: TestClient,
    payload: dict[str, Any],
    generator: StubReportGenerator,
    body: dict[str, Any],
) -> None:
    incident_id = incident_with_logs(client, payload)
    base = f"/api/v1/incidents/{incident_id}/reports"
    assert client.post(base, json=body).status_code == 422
    assert client.get(base).json()["total"] == 0
    assert generator.calls == []


def test_selected_evidence_only_is_sent(
    client: TestClient, payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    incident_id = incident_with_logs(client, payload)
    response = client.post(f"/api/v1/incidents/{incident_id}/reports", json={"event_ids": ["E003"]})
    assert response.status_code == 201
    assert response.json()["evidence_count"] == 1
    data = json.loads(generator.calls[0][1].content)
    assert [event["event_id"] for event in data["events"]] == ["E003"]


def test_unselected_citation_is_rejected(client: TestClient, payload: dict[str, Any]) -> None:
    incident_id = incident_with_logs(client, payload)
    response = client.post(f"/api/v1/incidents/{incident_id}/reports", json={"event_ids": ["E001"]})
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "unknown_evidence_reference"


def test_unknown_selection_is_rejected_before_generation(
    client: TestClient, payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    incident_id = incident_with_logs(client, payload)
    response = client.post(
        f"/api/v1/incidents/{incident_id}/reports", json={"event_ids": ["NOT-IN-INCIDENT"]}
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unknown_event_ids"
    assert generator.calls == []


def test_event_limit_requires_explicit_selection(
    client: TestClient, payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    event = payload["events"][0]
    payload["events"] = [{**event, "event_id": f"E{index:03d}"} for index in range(101)]
    incident_id = incident_with_logs(client, payload)
    base = f"/api/v1/incidents/{incident_id}/reports"
    assert client.post(base).status_code == 413
    assert generator.calls == []
    assert client.post(base, json={"event_ids": ["E003"]}).status_code == 201


def test_prompt_byte_limit_rejects_large_input(
    client: TestClient, payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    payload["events"] = [
        {**payload["events"][0], "event_id": f"E{index}", "message": "x" * 8192}
        for index in range(3)
    ]
    incident_id = incident_with_logs(client, payload)
    response = client.post(f"/api/v1/incidents/{incident_id}/reports")
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "prompt_limit_exceeded"
    assert generator.calls == []


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        (GenerationFailure.UNAVAILABLE, 503),
        (GenerationFailure.MODEL_NOT_INSTALLED, 503),
        (GenerationFailure.TIMEOUT, 504),
        (GenerationFailure.REMOTE_MODEL_BLOCKED, 502),
        (GenerationFailure.INVALID_RESPONSE, 502),
        (GenerationFailure.OUTPUT_TRUNCATED, 502),
    ],
)
def test_failed_attempts_are_saved(
    client: TestClient,
    payload: dict[str, Any],
    generator: StubReportGenerator,
    failure: GenerationFailure,
    expected_status: int,
) -> None:
    incident_id = incident_with_logs(client, payload)
    generator.failure = failure
    base = f"/api/v1/incidents/{incident_id}/reports"

    response = client.post(base)

    assert response.status_code == expected_status
    assert response.json()["detail"]["code"] == failure.value
    report_id = response.json()["detail"]["report_id"]
    saved = client.get(base + "/" + report_id)
    assert saved.status_code == 200
    assert saved.json()["state"] == "failed"
    assert saved.json()["document"] is None
    assert saved.json()["error_code"] == failure.value
    assert saved.json()["evidence_count"] == 6
    assert client.get(base).json()["total"] == 1


@pytest.mark.parametrize(
    "content",
    [
        "not JSON",
        "{}",
        '{"outcome":"confirmed_root_cause"}',
    ],
)
def test_invalid_model_document_is_not_accepted(
    client: TestClient, payload: dict[str, Any], generator: StubReportGenerator, content: str
) -> None:
    incident_id = incident_with_logs(client, payload)
    generator.content = content
    response = client.post(f"/api/v1/incidents/{incident_id}/reports")
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "invalid_report"


def test_report_snapshot_is_immutable_and_db_is_not_locked_during_model_call(
    client: TestClient,
    payload: dict[str, Any],
    generator: StubReportGenerator,
    database_engine: Engine,
) -> None:
    from datetime import UTC, datetime
    from uuid import UUID

    incident_id = incident_with_logs(client, payload)

    def attach_more_evidence() -> None:
        with Session(database_engine) as session:
            session.add(
                LogRecord(
                    incident_id=UUID(incident_id),
                    event_id="LATER",
                    timestamp=datetime.now(UTC),
                    service="payment",
                    level="INFO",
                    event="later",
                    message="Evidence attached while the report is being generated.",
                )
            )
            session.commit()

    generator.hook = attach_more_evidence
    response = client.post(f"/api/v1/incidents/{incident_id}/reports")
    assert response.status_code == 201
    assert response.json()["evidence_count"] == 6
    assert client.get(f"/api/v1/incidents/{incident_id}/logs").json()["total"] == 7
    saved = client.get(response.headers["location"]).json()
    assert saved["evidence_count"] == 6
    assert "LATER" not in [event["event_id"] for event in saved["snapshot"]["events"]]


def test_report_history_pagination_and_incident_isolation(
    client: TestClient, payload: dict[str, Any]
) -> None:
    first = incident_with_logs(client, payload)
    second = incident_with_logs(client, payload)
    first_base = f"/api/v1/incidents/{first}/reports"
    first_report = client.post(first_base).json()
    second_report = client.post(first_base).json()
    page = client.get(first_base, params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2
    assert page["items"][0]["id"] == first_report["id"]
    assert "snapshot" not in page["items"][0]
    assert "document" not in page["items"][0]
    assert client.get(f"/api/v1/incidents/{second}/reports").json()["total"] == 0
    assert (
        client.get(f"/api/v1/incidents/{second}/reports/{second_report['id']}").status_code == 404
    )


@pytest.mark.parametrize("suffix", ["", "/00000000-0000-0000-0000-000000000000"])
def test_missing_incident_report_history(client: TestClient, suffix: str) -> None:
    response = client.get(f"/api/v1/incidents/{uuid4()}/reports" + suffix)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "incident_not_found"


def test_missing_report_and_missing_incident_generation(client: TestClient) -> None:
    assert client.post(f"/api/v1/incidents/{uuid4()}/reports").status_code == 404
    incident_id = client.post("/api/v1/incidents", json={"title": "Existing"}).json()["id"]
    response = client.get(f"/api/v1/incidents/{incident_id}/reports/{uuid4()}")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "report_not_found"


def test_report_survives_restart_without_a_running_model(
    client: TestClient,
    payload: dict[str, Any],
    database_url: str,
) -> None:
    incident_id = incident_with_logs(client, payload)
    response = client.post(f"/api/v1/incidents/{incident_id}/reports")
    report = response.json()
    application = create_app(Settings(database_url=database_url))
    with TestClient(application) as restarted:
        saved = restarted.get(response.headers["location"])
    assert saved.status_code == 200
    assert saved.json() == report


def test_report_api_is_documented(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/incidents/{incident_id}/reports" in paths
    assert "/api/v1/incidents/{incident_id}/reports/{report_id}" in paths


def test_provider_failure_diagnostics_are_persisted(
    client: TestClient, payload: dict[str, Any], database_engine: Engine
) -> None:
    from uuid import UUID

    import httpx2

    from tests.fakes import chat_reply, model_tags
    from traceincident.api.dependencies import get_report_generator
    from traceincident.providers.ollama import OllamaReportGenerator
    from traceincident.storage.models import ReportRecord

    partial = '{"outcome":"hypotheses",'

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json=model_tags()
            if request.url.path == "/api/tags"
            else chat_reply(
                done_reason="length", message={"role": "assistant", "content": partial}
            ),
        )

    generator = OllamaReportGenerator("fixture:latest", transport=httpx2.MockTransport(handler))
    client.app.dependency_overrides[get_report_generator] = lambda: generator
    incident_id = incident_with_logs(client, payload)

    response = client.post(f"/api/v1/incidents/{incident_id}/reports")

    assert response.status_code == 502
    report_id = response.json()["detail"]["report_id"]
    saved = client.get(f"/api/v1/incidents/{incident_id}/reports/{report_id}").json()
    assert saved["state"] == "failed"
    assert saved["model_digest"] == "a" * 64
    assert saved["input_tokens"] == 100
    assert saved["output_tokens"] == 80
    assert "raw_output" not in saved
    with Session(database_engine) as session:
        assert session.get(ReportRecord, UUID(report_id)).raw_output == partial


def test_history_queries_only_summary_data(
    client: TestClient, payload: dict[str, Any], database_engine: Engine
) -> None:
    from sqlalchemy import event

    incident_id = incident_with_logs(client, payload)
    base = f"/api/v1/incidents/{incident_id}/reports"
    created = client.post(base).json()
    statements = []

    def capture(_connection, _cursor, statement, _parameters, _context, _executemany):
        if "FROM reports" in statement:
            statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        response = client.get(base)
    finally:
        event.remove(Engine, "before_cursor_execute", capture)

    assert response.status_code == 200
    summary = response.json()["items"][0]
    assert summary["id"] == created["id"]
    assert summary["outcome"] == "hypotheses"
    assert summary["evidence_count"] == 6
    assert all("reports.raw_output" not in statement for statement in statements)
    assert all("reports.prompt_messages" not in statement for statement in statements)
    assert any("json_array_length" in statement for statement in statements)
