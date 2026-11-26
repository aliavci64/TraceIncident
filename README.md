# TraceIncident

Evidence-driven software incident investigation.

TraceIncident stores incident evidence and prepares verifiable log summaries for software incident investigations. AI-generated investigation and knowledge retrieval are planned.

## Current capabilities

- A FastAPI application with a health endpoint and interactive API documentation.
- A log-summary endpoint that counts ERROR and CRITICAL records by service.
- Evidence IDs preserved in input order.
- Persistent incident records and incident-scoped log evidence in SQLite.
- Paginated incident and evidence lists, with summaries computed from stored evidence.
- Atomic evidence batches: conflicting IDs reject the entire batch without partial writes.
- Versioned database migrations with Alembic.
- Input validation for required fields, timezone-aware ISO timestamps, supported severity levels, unique evidence IDs, and batch size.
- Domain logic independent of HTTP and model providers.
- Unit and API integration tests, linting, formatting, strict type checking, and a dependency lockfile.

This is a local development service. It does not yet authenticate users, diagnose root causes, or call an LLM.

## Requirements and setup

Python 3.12–3.14 and [uv](https://docs.astral.sh/uv/getting-started/installation/).

From the project root:

~~~bash
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked uvicorn traceincident.main:create_app --factory --reload
~~~

The default development server listens on the local machine only.

- Interactive documentation: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health
- Log summary: POST http://127.0.0.1:8000/api/v1/logs/summary

## Incident workflow

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | /api/v1/incidents | Create an incident |
| GET | /api/v1/incidents | List incidents, newest first |
| GET | /api/v1/incidents/{incident_id} | Read an incident |
| POST | /api/v1/incidents/{incident_id}/logs | Attach a validated log batch |
| GET | /api/v1/incidents/{incident_id}/logs | List evidence in ingestion order |
| GET | /api/v1/incidents/{incident_id}/summary | Summarize all stored evidence |

Create an incident through the interactive documentation or send:

~~~bash
curl --fail-with-body -X POST http://127.0.0.1:8000/api/v1/incidents -H 'Content-Type: application/json' -d '{"title":"Payment timeouts","description":"Synthetic payment-provider incident."}'
~~~

Copy the returned incident ID into the documentation's incident-specific endpoints. Attach the batch from the example request below to the incident's logs endpoint, then retrieve its summary. Evidence remains available after restarting the application.

List endpoints accept a limit of 1–100 and a non-negative offset; the default page size is 20. Responses contain items, total, limit, and offset. Missing incidents return 404; IDs already attached to the same incident return 409. The same event ID can belong to separate incidents.

## Example request

The example data is synthetic. With the server running, use a separate terminal from the project root:

~~~bash
curl --fail-with-body -X POST http://127.0.0.1:8000/api/v1/logs/summary -H 'Content-Type: application/json' --data-binary @examples/log-summary-request.json
~~~

Expected response:

~~~json
{
  "total_events": 6,
  "error_count": 3,
  "errors_by_service": {"payment": 2, "checkout": 1},
  "error_event_ids": ["E003", "E004", "E005"]
}
~~~

This endpoint computes a summary without storing the batch. To retain evidence, use the incident-specific logs endpoint. Summaries report observed errors; they do not establish a root cause.

## Database configuration

The default database is data/traceincident.db, relative to the working directory. Run commands from the project root. The database directory is created automatically; apply migrations before using incident endpoints.

Set TRACEINCIDENT_DATABASE_URL to use another SQLite file. For example, sqlite:////absolute/path/traceincident.db selects an absolute path on Unix. Only SQLite is currently supported.

Database files are excluded from Git. Each machine has its own local database; cloning or pulling the repository transfers code and migrations, not incident data. Back up the SQLite database separately when needed.

## Quality checks

~~~bash
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest --cov --cov-report=term-missing
uv build
~~~

Tests run offline without credentials or model-provider calls. Integration tests migrate temporary databases and never use the development database. They cover persistence across application instances, evidence isolation, atomic batch rejection, and migration upgrade/downgrade behavior. CI runs the checks on pushes and pull requests using Python 3.12, 3.13, and 3.14.

## Layout

~~~text
src/traceincident/
  api/                  Request validation, HTTP routes, database dependencies
  domain/               Incident, log, summary, and pagination data
  services/             Incident operations and deterministic analysis
  storage/              SQLAlchemy models, database configuration, persistence
  config.py             Environment-based application settings
  main.py               Application factory
tests/
  unit/                 Analysis behavior
  integration/          HTTP contract and validation
examples/               Synthetic request data
migrations/             Versioned database schema changes
alembic.ini             Migration configuration
.github/workflows/      Automated checks
~~~
