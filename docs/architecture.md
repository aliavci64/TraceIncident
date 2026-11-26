# Architecture

## Implemented flow

HTTP request → Pydantic request validation → domain events → summary service → response schema → JSON response.

The application factory registers routes and keeps application construction explicit. Each test can create an independent application instance.

## Responsibilities

- The API layer owns HTTP, validation, and serialization.
- Domain dataclasses describe events and summaries without importing FastAPI or Pydantic.
- The summary service accepts an iterable of domain events. It does not open files, store data, call external services, or depend on HTTP.
- The service visits input once and preserves evidence IDs in input order. It does not sort by timestamp or infer temporal causality.

The API creates domain objects explicitly rather than letting transport objects spread into the analysis service. This boundary will allow file ingestion and future investigation tools to reuse the analysis.

## Input contract

Each request contains 1–1000 events. Required event fields are event_id, timestamp, service, level, event, and message.

Text fields are trimmed and must remain non-empty. Event ID, service, and event name are limited to 128 characters; message is limited to 8192 characters. Unknown fields are rejected.

Timestamps must be ISO 8601 strings with a timezone. Numeric epoch timestamps and naive datetimes are rejected.

Supported severity values are DEBUG, INFO, WARN, ERROR, and CRITICAL. ERROR and CRITICAL count as errors. The API does not silently map other providers' severity names.

Event IDs must be unique within a request after whitespace normalization. This avoids ambiguous references to evidence. Provider-specific identifiers and normalization belong in future ingestion adapters.

Invalid requests return HTTP 422. An empty collection is valid for the internal summarizer and produces a zero summary; the public endpoint requires at least one event.

## Current boundaries

Nothing is persisted. A successful request means that the batch was summarized, not stored or investigated. The health endpoint reports application liveness only.

Validation limits are applied after JSON parsing; they are not a transport-level body-size limit. Authentication, rate limits, transport limits, redaction policy, and persistent storage must be implemented before deployment with real incident data.

AI claims will need evaluation beyond counting source references. Citation existence, evidence support, and root-cause correctness are separate properties. The current milestone does not produce AI claims.

