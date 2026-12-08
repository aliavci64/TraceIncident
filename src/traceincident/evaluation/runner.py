import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy.orm import sessionmaker

from traceincident.api.report_schemas import ReportResponse
from traceincident.domain.reports import ReportGenerationError, ReportRun, ReportState
from traceincident.evaluation.schemas import (
    CaseResult,
    EvaluationCase,
    EvaluationCheck,
    EvaluationResult,
)
from traceincident.services.incidents import IncidentService
from traceincident.services.reports import (
    MAX_REPORT_EVENTS,
    ReportGenerator,
    ReportService,
    prepare_messages,
)
from traceincident.storage.database import create_database_engine
from traceincident.storage.incidents import SqlAlchemyIncidentStore
from traceincident.storage.models import Base
from traceincident.storage.reports import SqlAlchemyReportStore


def load_cases(directory: Path) -> list[EvaluationCase]:
    paths = sorted(directory.glob("*.json"))
    if not paths:
        raise ValueError(f"No evaluation cases found in {directory}")
    cases = [EvaluationCase.model_validate_json(path.read_text(encoding="utf-8")) for path in paths]
    identifiers = [case.id for case in cases]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Evaluation case IDs must be unique")
    return cases


def check_report(case: EvaluationCase, run: ReportRun) -> CaseResult:
    observed = {
        event_id
        for finding in (run.document.findings if run.document else ())
        for event_id in finding.event_ids
    }
    missing = sorted(set(case.required_finding_event_ids) - observed)
    return CaseResult(
        case_id=case.id,
        checks=[
            EvaluationCheck(
                name="generation_succeeded",
                passed=run.state == ReportState.SUCCEEDED,
                detail=run.error_code.value if run.error_code else run.state.value,
            ),
            EvaluationCheck(
                name="expected_outcome",
                passed=run.outcome == case.expected_outcome,
                detail=f"Expected {case.expected_outcome}; received {run.outcome}",
            ),
            EvaluationCheck(
                name="required_finding_citations",
                passed=not missing,
                detail=f"Missing finding citations: {', '.join(missing)}"
                if missing
                else "Required IDs occur in findings; semantic support requires human review",
            ),
        ],
        review_questions=case.review_questions,
        report=ReportResponse.model_validate(run),
        prompt_messages=[asdict(message) for message in run.prompt_messages],
        raw_output=run.raw_output,
    )


def evaluate(
    cases: Sequence[EvaluationCase],
    generator: ReportGenerator,
    checkpoint: Callable[[EvaluationResult], None] | None = None,
) -> EvaluationResult:
    if not cases:
        raise ValueError("At least one evaluation case is required")
    serialized = json.dumps(
        [case.model_dump(mode="json") for case in cases],
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    result = EvaluationResult(
        dataset_digest=hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
        status="running",
        total_cases=len(cases),
        results=[],
    )
    with TemporaryDirectory(prefix="traceincident-evaluation-") as directory:
        engine = create_database_engine(f"sqlite:///{Path(directory) / 'evaluation.db'}")
        try:
            Base.metadata.create_all(engine)
            sessions = sessionmaker(engine, expire_on_commit=False)
            store = SqlAlchemyReportStore(sessions)
            reports = ReportService(store, generator)
            incidents_to_evaluate = []
            for case in cases:
                with sessions() as session:
                    incidents = IncidentService(SqlAlchemyIncidentStore(session))
                    incident = incidents.create(case.incident.title, case.incident.description)
                    incidents.append_logs(
                        incident.id, [event.to_domain() for event in case.evidence.events]
                    )
                prepare_messages(store.load_snapshot(incident.id, None, MAX_REPORT_EVENTS))
                incidents_to_evaluate.append((case, incident.id))
            if checkpoint:
                checkpoint(result.model_copy(deep=True))
            for case, incident_id in incidents_to_evaluate:
                try:
                    run = reports.create(incident_id)
                except ReportGenerationError as error:
                    run = reports.get(incident_id, error.run_id)
                result.results.append(check_report(case, run))
                if len(result.results) == len(cases):
                    result.status = "completed"
                if checkpoint:
                    checkpoint(result.model_copy(deep=True))
        finally:
            engine.dispose()
    return result
