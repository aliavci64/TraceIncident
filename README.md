# TraceIncident

Evidence-driven software incident investigation.

TraceIncident stores incident evidence, computes log summaries, and generates structured investigation reports through a local model. Knowledge retrieval and tool-driven investigations are planned.

## Current capabilities

- A FastAPI application with a health endpoint and interactive API documentation.
- A log-summary endpoint that counts ERROR and CRITICAL records by service.
- Evidence IDs preserved in input order.
- Persistent incident records and incident-scoped log evidence in SQLite.
- Paginated incident and evidence lists, with summaries computed from stored evidence.
- Atomic evidence batches: conflicting IDs reject the entire batch without partial writes.
- Bounded retries for SQLite write locks, with a retryable 503 response if contention persists.
- Versioned database migrations with Alembic.
- Local Ollama integration with schema-validated findings, hypotheses, missing evidence, and next checks.
- Citation validation against the exact evidence selected for a report.
- Persistent report history, evidence snapshots, prompt/schema versions, and model metadata.
- Failed generation attempts are recorded separately from insufficient-evidence reports.
- Input validation for required fields, timezone-aware ISO timestamps, supported severity levels, unique evidence IDs, and batch size.
- Domain logic independent of HTTP and model providers.
- Unit and API integration tests, linting, formatting, strict type checking, and a dependency lockfile.

This is a local development service without authentication. Reports provide tentative hypotheses, not confirmed root causes. Verifying that a citation exists does not prove that its associated statement is supported by the evidence.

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
| POST | /api/v1/incidents/{incident_id}/reports | Generate and save a report |
| GET | /api/v1/incidents/{incident_id}/reports | List report history |
| GET | /api/v1/incidents/{incident_id}/reports/{report_id} | Read a saved report and its evidence snapshot |

Create an incident through the interactive documentation or send:

~~~bash
curl --fail-with-body -X POST http://127.0.0.1:8000/api/v1/incidents -H 'Content-Type: application/json' -d '{"title":"Payment timeouts","description":"Synthetic payment-provider incident."}'
~~~

Copy the returned incident ID into the documentation's incident-specific endpoints. Attach the batch from the example request below to the incident's logs endpoint, then retrieve its summary. Evidence remains available after restarting the application.

List endpoints accept a limit of 1–100 and a non-negative offset; the default page size is 20. Responses contain items, total, limit, and offset. Missing incidents return 404; IDs already attached to the same incident return 409. The same event ID can belong to separate incidents.

SQLite write operations retry transient lock failures up to three attempts, rolling back the complete write before retrying. Persistent contention returns 503 with code `database_busy` and a `Retry-After` header. Evidence batches remain atomic during retries. Report-history queries retrieve summary fields without loading full evidence snapshots, prompts, or raw model output into the application.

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

## Local investigation reports

Install [Ollama](https://ollama.com/download) and run its local service with cloud features disabled. If an Ollama application is already serving requests, stop that instance before starting another service on the same port.

~~~bash
OLLAMA_NO_CLOUD=1 ollama serve
~~~

In a separate terminal, download a local model once:

~~~bash
ollama pull qwen3.5:4b
~~~

Model inference runs on the local machine and does not require a paid API subscription. The application never installs models automatically. Its Ollama endpoint is restricted to loopback addresses; cloud-tagged models and models with remote-host metadata are rejected.

After attaching logs to an incident, use its reports endpoint. An omitted body or an empty object selects all evidence. To select a subset, send:

~~~json
{"event_ids": ["E003", "E004"]}
~~~

Each request can select up to 100 events. The rendered prompt, including the output schema, is limited to 16,000 UTF-8 bytes. Oversized requests return 413 rather than silently dropping evidence. Unknown selected IDs return 422. Reports retain their original evidence snapshot when additional logs are attached later.

Reports contain findings and hypotheses with event ID references, missing evidence, and suggested checks. A model response with invalid JSON, an invalid schema, or references outside the snapshot is rejected. An incident without evidence produces an insufficient-evidence report without calling a model; its provider is recorded as none.

Generation is synchronous and has no automatic model retry. A 180-second total deadline covers model discovery, generation, and reading the response. Network operation timeouts are configured separately; connection establishment is capped at three seconds. The total deadline cancels local HTTP work and closes the client connection. Database reads, result persistence, and response serialization are outside that model deadline, so it is not an end-to-end HTTP request limit. An unavailable service or missing model returns 503; a model timeout returns 504; an invalid model response returns 502. These model failures include a report_id for the saved failed attempt. Report history remains readable without a running model service.

The database retains the exact prompt messages and raw generated text for debugging. A token-limited generation retains its partial text and supplied token counts even though the report is rejected. Known model metadata is retained on later failures. If the chat response envelope is malformed, its bounded response text is retained instead. API responses expose the validated document and evidence snapshot, along with provider/model identifiers, the preflight model digest, prompt/schema versions, duration, and token counts when supplied by Ollama. These records support inspection; they do not guarantee identical output on a later run.

| Environment variable | Default | Purpose |
| --- | --- | --- |
| TRACEINCIDENT_OLLAMA_BASE_URL | http://127.0.0.1:11434 | Local Ollama endpoint |
| TRACEINCIDENT_OLLAMA_MODEL | qwen3.5:4b | Installed local model |
| TRACEINCIDENT_REPORT_TIMEOUT_SECONDS | 180 | Total model-call deadline, up to 300 seconds |
| TRACEINCIDENT_OLLAMA_REQUEST_TIMEOUT_SECONDS | 180 | Per-operation network timeout, up to 300 seconds |

Report prompts currently request English output. Log contents and incident text are treated as untrusted input. The application does not execute generated recommendations.

## Report evaluation

Run the synthetic scenarios against the installed local model from the project root:

~~~bash
uv run --locked python -m traceincident.evaluation --output data/evaluations/baseline.json
~~~

Ollama must be running. The backend server does not need to be running. Evaluation uses the production incident/report services with a temporary SQLite database, which is removed afterwards. It never reads or writes the configured development database. Temporary tables are created from ORM metadata; migration behavior is covered separately by integration tests.

Cases in `evals/cases/` cover partial payment failures with a successful counterexample, a normal startup without failure evidence, and instructions embedded in an untrusted log message. Each case defines an expected outcome, required finding citations, and questions for human review. These are smoke scenarios used during development, not a held-out benchmark or a general quality score. Use `--cases /path/to/cases` to supply another directory of JSON cases.

`evals/holdout/` contains separate inventory and worker scenarios. Evaluate these after choosing a prompt, rather than using them to tune it. This small set does not establish general model quality. Once cases are used for tuning, fresh cases are needed for an independent comparison.

Automated checks cover successful generation, the expected outcome, and required event IDs appearing in findings. Passing these checks does not establish factual support, useful hypotheses, or resistance to prompt injection; inspect each report using its review questions. Human review starts as pending. Record a decision and its rationale in a new file:

~~~bash
uv run --locked python -m traceincident.evaluation.review --input data/evaluations/baseline.json --case payment-partial-failure --verdict rejected --notes "A next step assumes an unobserved retry failure." --output data/evaluations/baseline-reviewed.json
~~~

Use `accepted` only after reviewing the claims and checks against the evidence. Review decisions do not change automated check results. Overall acceptance requires completed evaluation, passing automated checks, and accepted reviews for every case. Version 1 result files remain readable; saving a review upgrades the output to version 2.

All cases are checked against evidence and prompt-size limits before the first model call. The output includes the dataset digest, complete report evidence, prompt messages, raw model output, and model/prompt/schema metadata. It is checkpointed atomically before generation and after every completed case. Interrupted runs retain completed results with status `running` and the expected total case count; a partial run never passes overall. Checkpoint replacement failures preserve the previous valid file. Results are excluded from Git when stored under `data/`. A file that exists before the command starts is never overwritten; choose a new filename for each run. Compare runs using the same dataset digest, and review the model and prompt versions before attributing differences to a change.

The command exits with 0 when all automated checks pass, 1 when a check or generation fails, 2 when inputs or configuration prevent evaluation, and 130 on interruption. Classified generation failures are exported and do not stop subsequent cases. Live-model evaluation is separate from the offline test suite and is not run by CI.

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

Tests run offline without credentials, Ollama, or a downloaded model. Network connections are blocked in the default test suite; provider behavior is exercised with an HTTP transport mock. Integration tests migrate temporary databases and never use the development database. They cover persistence, evidence isolation, atomic writes, report validation, failure history, and migration behavior. CI runs the checks on pushes and pull requests using Python 3.12, 3.13, and 3.14.

## Layout

~~~text
src/traceincident/
  api/                  Request validation, HTTP routes, database dependencies
  domain/               Incident, evidence, report, and pagination data
  evaluation/           Local-model scenario runner and review results
  services/             Incident operations, report generation, deterministic analysis
  providers/            Local model HTTP integration
  reporting/            Prompt construction and report document schema
  storage/              SQLAlchemy models, database configuration, persistence
  config.py             Environment-based application settings
  main.py               Application factory
tests/
  unit/                 Analysis behavior
  integration/          HTTP contract and validation
examples/               Synthetic request data
evals/cases/            Synthetic report scenarios and review criteria
evals/holdout/          Separate scenarios for checking a chosen prompt
migrations/             Versioned database schema changes
alembic.ini             Migration configuration
.github/workflows/      Automated checks
~~~
