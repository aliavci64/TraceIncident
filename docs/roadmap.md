# Roadmap

## Milestone 1 — Validated evidence summary

Implemented: project layout, application factory, log schema, deterministic summaries, unit and integration tests, lint/type/format configuration, locked dependencies, and CI configuration.

## Milestone 2 — Persistent incidents

Create incidents, attach evidence, retrieve incident history, and introduce database migrations. Define evidence ownership and identifiers before adding generated findings.

## Milestone 3 — Structured AI reports

Support local model inference through a model-provider boundary, structured findings, source references, explicit insufficient-evidence outcomes, and provider failure handling. Hosted providers will be optional integrations. Keep the default test suite offline with deterministic provider substitutes.

## Milestone 4 — Retrieval and evaluation

Ingest operational guides, retrieve relevant evidence, and compare retrieval approaches. Keep held-out incident scenarios separate from development examples. Measure evidence support and incorrect conclusions.

## Milestone 5 — Bounded investigations

Add evidence-query tools, investigation state, time and cost limits, and controlled stopping. Persist the evidence and configuration used for each run.

## Milestone 6 — Demo and measured results

Add an investigation interface, containerized setup, observability, deployment configuration, and reproducible evaluation reports. Document strengths and limitations using actual results.

