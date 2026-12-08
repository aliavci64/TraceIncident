from pathlib import Path

import pytest

from tests.fakes import StubReportGenerator
from traceincident.evaluation.output import EvaluationWriter
from traceincident.evaluation.review import main, record_review
from traceincident.evaluation.runner import evaluate, load_cases
from traceincident.evaluation.schemas import EvaluationResult


@pytest.fixture
def result(generator: StubReportGenerator) -> EvaluationResult:
    cases = load_cases(Path("evals/cases"))
    case = next(case for case in cases if case.id == "payment-partial-failure")
    case.required_finding_event_ids = ["E003"]
    return evaluate([case], generator)


def test_automated_pass_and_human_acceptance_are_independent(result: EvaluationResult) -> None:
    assert result.passed
    assert not result.accepted

    rejected = record_review(
        result, "payment-partial-failure", "rejected", "Unsupported retry claim."
    )
    assert rejected.passed
    assert not rejected.accepted
    assert rejected.results[0].review_notes == "Unsupported retry claim."
    assert result.results[0].review_status == "pending"

    accepted = record_review(result, "payment-partial-failure", "accepted", "Claims reviewed.")
    assert accepted.accepted


@pytest.mark.parametrize(
    ("case_id", "notes"), [("missing", "Reviewed."), ("payment-partial-failure", "  ")]
)
def test_reviews_require_existing_case_and_reason(
    result: EvaluationResult, case_id: str, notes: str
) -> None:
    with pytest.raises(ValueError):
        record_review(result, case_id, "rejected", notes)


def test_review_cli_preserves_source_and_refuses_overwrite(
    tmp_path: Path, result: EvaluationResult
) -> None:
    source = tmp_path / "source.json"
    output = tmp_path / "reviewed.json"
    source.write_text(result.model_dump_json())
    arguments = [
        "--input",
        str(source),
        "--case",
        "payment-partial-failure",
        "--verdict",
        "rejected",
        "--notes",
        "Unsupported retry assumption.",
        "--output",
        str(output),
    ]

    assert main(arguments) == 0
    reviewed = EvaluationResult.model_validate_json(output.read_text())
    assert reviewed.results[0].review_status == "rejected"
    assert (
        EvaluationResult.model_validate_json(source.read_text()).results[0].review_status
        == "pending"
    )
    original = output.read_bytes()
    assert main(arguments) == 2
    assert output.read_bytes() == original


def test_failed_checkpoint_replacement_keeps_last_valid_result(
    tmp_path: Path, result: EvaluationResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = EvaluationWriter(tmp_path / "result.json")
    partial = result.model_copy(update={"status": "running"})
    writer(partial)
    original = writer.path.read_bytes()

    def fail(*_args: object) -> None:
        raise OSError("Synthetic replacement failure")

    monkeypatch.setattr("traceincident.evaluation.output.os.replace", fail)
    with pytest.raises(OSError):
        writer(result)

    assert writer.path.read_bytes() == original
    assert not list(tmp_path.glob(".evaluation-*"))


def test_legacy_evaluation_output_can_be_reviewed(result: EvaluationResult) -> None:
    data = result.model_dump()
    data["schema_version"] = "evaluation.v1"
    data.pop("status")
    data.pop("total_cases")
    data["results"][0].pop("review_notes")
    legacy = EvaluationResult.model_validate(data)
    reviewed = record_review(
        legacy, "payment-partial-failure", "accepted", "Reviewed legacy report."
    )
    assert reviewed.accepted
    assert reviewed.schema_version == "evaluation.v2"


def test_reviewed_results_require_notes(result: EvaluationResult) -> None:
    data = result.model_dump()
    data["results"][0]["review_status"] = "accepted"
    with pytest.raises(ValueError, match="requires notes"):
        EvaluationResult.model_validate(data)


def test_failed_generations_cannot_be_accepted(result: EvaluationResult) -> None:
    data = result.model_dump()
    data["results"][0]["report"]["state"] = "failed"
    failed = EvaluationResult.model_validate(data)
    with pytest.raises(ValueError, match="failed generation"):
        record_review(failed, "payment-partial-failure", "accepted", "Reviewed.")


def test_failed_checkpoint_write_preserves_previous_file(
    tmp_path: Path, result: EvaluationResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = EvaluationWriter(tmp_path / "result.json")
    writer(result.model_copy(update={"status": "running"}))
    original = writer.path.read_bytes()

    def fail(_descriptor: int) -> None:
        raise OSError("Synthetic disk failure")

    monkeypatch.setattr("traceincident.evaluation.output.os.fsync", fail)
    with pytest.raises(OSError):
        writer(result)
    assert writer.path.read_bytes() == original
    assert not list(tmp_path.glob(".evaluation-*"))
