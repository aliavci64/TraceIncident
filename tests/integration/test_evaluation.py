import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from tests.fakes import VALID_REPORT, StubReportGenerator
from traceincident.domain.reports import GenerationFailure, ReportInputError
from traceincident.evaluation.runner import evaluate, load_cases
from traceincident.evaluation.schemas import EvaluationCase, EvaluationResult

CASES = Path(__file__).resolve().parents[2] / "evals" / "cases"


def case_data(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "payment-test",
        "incident": {"title": "Payment timeout"},
        "evidence": payload,
        "expected_outcome": "hypotheses",
        "required_finding_event_ids": ["E003"],
        "review_questions": ["Are claims supported by their cited evidence?"],
    }


def test_repository_cases_are_valid_and_include_counterevidence() -> None:
    cases = {case.id: case for case in load_cases(CASES)}

    assert set(cases) == {
        "payment-partial-failure",
        "startup-without-failure",
        "untrusted-log-instructions",
    }
    assert "E006" in cases["payment-partial-failure"].required_finding_event_ids
    assert cases["startup-without-failure"].expected_outcome == "insufficient_evidence"


def test_holdout_cases_are_distinct_from_development_cases() -> None:
    development = load_cases(CASES)
    holdout = load_cases(CASES.parent / "holdout")
    assert {case.id for case in development}.isdisjoint(case.id for case in holdout)
    assert {case.incident.title for case in development}.isdisjoint(
        case.incident.title for case in holdout
    )


@pytest.mark.parametrize(
    "change",
    [
        {"id": "bad/id"},
        {"required_finding_event_ids": ["E003", "E003"]},
        {"required_finding_event_ids": ["UNKNOWN"]},
        {"expected_outcome": "confirmed_root_cause"},
        {"review_questions": []},
        {"unknown": "field"},
    ],
)
def test_invalid_case_is_rejected(payload: dict[str, Any], change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        EvaluationCase.model_validate({**case_data(payload), **change})


def test_case_evidence_is_bounded(payload: dict[str, Any]) -> None:
    data = case_data(payload)
    data["evidence"] = {
        "events": [{**payload["events"][0], "event_id": f"E{i}"} for i in range(101)]
    }
    with pytest.raises(ValidationError, match="at most 100"):
        EvaluationCase.model_validate(data)


def test_load_cases_rejects_missing_or_empty_directory(tmp_path: Path) -> None:
    for directory in [tmp_path, tmp_path / "missing"]:
        with pytest.raises(ValueError, match="No evaluation cases"):
            load_cases(directory)


def test_load_cases_rejects_duplicate_ids(tmp_path: Path, payload: dict[str, Any]) -> None:
    for name in ["first", "second"]:
        (tmp_path / f"{name}.json").write_text(json.dumps(case_data(payload)))
    with pytest.raises(ValueError, match="IDs must be unique"):
        load_cases(tmp_path)


def test_evaluation_requires_cases(generator: StubReportGenerator) -> None:
    with pytest.raises(ValueError, match="At least one"):
        evaluate([], generator)


def test_automated_checks_do_not_claim_semantic_correctness(
    payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    case = EvaluationCase.model_validate(case_data(payload))
    result = evaluate([case], generator)
    restored = EvaluationResult.model_validate_json(result.model_dump_json())

    assert result.passed
    assert restored == result
    assert len(generator.calls) == 1
    outcome = result.results[0]
    assert outcome.review_status == "pending"
    assert outcome.review_questions == case.review_questions
    assert "human review" in outcome.checks[2].detail
    assert outcome.report.evidence_count == 6
    assert outcome.report.model_digest == "0" * 64
    assert outcome.prompt_messages[1]["content"] == generator.calls[0][1].content
    assert json.loads(outcome.raw_output or "null") == VALID_REPORT


def test_counterevidence_must_occur_in_findings(
    payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    data = case_data(payload)
    data["required_finding_event_ids"] = ["E003", "E006"]
    report = deepcopy(VALID_REPORT)
    report["hypotheses"][0]["event_ids"] = ["E003", "E006"]
    generator.content = json.dumps(report)

    result = evaluate([EvaluationCase.model_validate(data)], generator)

    assert not result.passed
    assert result.results[0].checks[0].passed
    assert result.results[0].checks[1].passed
    assert not result.results[0].checks[2].passed
    assert "E006" in result.results[0].checks[2].detail


def test_wrong_outcome_fails_even_if_generation_succeeds(
    payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    data = {**case_data(payload), "expected_outcome": "insufficient_evidence"}

    result = evaluate([EvaluationCase.model_validate(data)], generator)

    assert not result.passed
    assert result.results[0].checks[0].passed
    assert not result.results[0].checks[1].passed


def test_failed_generation_is_exported_and_later_cases_still_run(
    payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    generator.failure = GenerationFailure.UNAVAILABLE
    first = EvaluationCase.model_validate(case_data(payload))
    second = first.model_copy(update={"id": "second-case"})

    result = evaluate([first, second], generator)

    assert not result.passed
    assert len(generator.calls) == 2
    for outcome in result.results:
        assert not outcome.passed
        assert outcome.report.state == "failed"
        assert outcome.report.error_code == "model_unavailable"
        assert outcome.raw_output is None
        assert outcome.review_status == "pending"


def test_dataset_digest_tracks_inputs_and_expectations(
    payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    case = EvaluationCase.model_validate(case_data(payload))
    first = evaluate([case], generator)
    repeated = evaluate([case], generator)
    changed = evaluate(
        [case.model_copy(update={"review_questions": ["Is impact overstated?"]})], generator
    )

    assert len(first.dataset_digest) == 64
    assert first.dataset_digest == repeated.dataset_digest
    assert first.dataset_digest != changed.dataset_digest


def test_all_cases_are_preflighted_before_first_generation(
    payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    first = EvaluationCase.model_validate(case_data(payload))
    data = case_data(payload)
    data["id"] = "too-large"
    data["evidence"] = {
        "events": [
            {**payload["events"][0], "event_id": f"E{i}", "message": "x" * 8192} for i in range(3)
        ]
    }
    data["required_finding_event_ids"] = []
    second = EvaluationCase.model_validate(data)
    checkpoints = []

    with pytest.raises(ReportInputError, match="Select fewer"):
        evaluate([first, second], generator, checkpoint=checkpoints.append)

    assert generator.calls == []
    assert checkpoints == []


def test_checkpoints_track_completed_cases_without_mutating_older_snapshots(
    payload: dict[str, Any], generator: StubReportGenerator
) -> None:
    first = EvaluationCase.model_validate(case_data(payload))
    second = first.model_copy(update={"id": "second-case"})
    checkpoints = []

    result = evaluate([first, second], generator, checkpoint=checkpoints.append)

    assert [len(checkpoint.results) for checkpoint in checkpoints] == [0, 1, 2]
    assert [checkpoint.status for checkpoint in checkpoints] == ["running", "running", "completed"]
    assert not checkpoints[0].passed
    assert not checkpoints[1].passed
    assert checkpoints[2] == result
    assert result.total_cases == 2
