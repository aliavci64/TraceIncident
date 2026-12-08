import json
from pathlib import Path
from typing import Any

import pytest

from tests.fakes import StubReportGenerator
from traceincident.domain.reports import GenerationFailure
from traceincident.evaluation.__main__ import main
from traceincident.evaluation.schemas import EvaluationResult


def write_case(tmp_path: Path, payload: dict[str, Any]) -> Path:
    directory = tmp_path / "cases"
    directory.mkdir()
    (directory / "payment.json").write_text(
        json.dumps(
            {
                "id": "payment-test",
                "incident": {"title": "Payment timeout"},
                "evidence": payload,
                "expected_outcome": "hypotheses",
                "required_finding_event_ids": ["E003"],
                "review_questions": ["Are findings supported by the cited logs?"],
            }
        )
    )
    return directory


def test_cli_exports_results_without_touching_development_database(
    tmp_path: Path,
    payload: dict[str, Any],
    generator: StubReportGenerator,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = write_case(tmp_path, payload)
    database = tmp_path / "development.db"
    database.write_bytes(b"existing development data")
    monkeypatch.setenv("TRACEINCIDENT_DATABASE_URL", f"sqlite:///{database}")
    monkeypatch.setattr(
        "traceincident.evaluation.__main__.OllamaReportGenerator",
        lambda *_args, **_kwargs: generator,
    )
    output = tmp_path / "results" / "evaluation.json"

    code = main(["--cases", str(cases), "--output", str(output)])

    assert code == 0
    result = EvaluationResult.model_validate_json(output.read_text())
    assert result.passed
    assert result.results[0].report.snapshot.incident.title == "Payment timeout"
    assert database.read_bytes() == b"existing development data"
    assert "human review pending" in capsys.readouterr().out


def test_cli_failed_checks_return_nonzero_with_saved_results(
    tmp_path: Path,
    payload: dict[str, Any],
    generator: StubReportGenerator,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = write_case(tmp_path, payload)
    generator.failure = GenerationFailure.TIMEOUT
    monkeypatch.setattr(
        "traceincident.evaluation.__main__.OllamaReportGenerator",
        lambda *_args, **_kwargs: generator,
    )
    output = tmp_path / "evaluation.json"

    assert main(["--cases", str(cases), "--output", str(output)]) == 1

    result = EvaluationResult.model_validate_json(output.read_text())
    assert result.results[0].report.error_code == "model_timeout"
    assert "FAIL payment-test" in capsys.readouterr().out


def test_cli_preserves_existing_output(
    tmp_path: Path, payload: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    cases = write_case(tmp_path, payload)
    output = tmp_path / "existing.json"
    output.write_text("previous results")

    assert main(["--cases", str(cases), "--output", str(output)]) == 2
    assert output.read_text() == "previous results"
    assert "Evaluation could not run" in capsys.readouterr().err


def test_cli_rejects_invalid_cases_before_creating_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = tmp_path / "cases"
    cases.mkdir()
    (cases / "invalid.json").write_text('{"unexpected": true}')
    output = tmp_path / "evaluation.json"

    assert main(["--cases", str(cases), "--output", str(output)]) == 2
    assert not output.exists()
    assert "Evaluation could not run" in capsys.readouterr().err


def test_interrupted_evaluation_preserves_completed_results(
    tmp_path: Path,
    payload: dict[str, Any],
    generator: StubReportGenerator,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = write_case(tmp_path, payload)
    second = json.loads((cases / "payment.json").read_text())
    second["id"] = "second-case"
    (cases / "second.json").write_text(json.dumps(second))

    def interrupt_second_case() -> None:
        if len(generator.calls) == 2:
            raise KeyboardInterrupt

    generator.hook = interrupt_second_case
    monkeypatch.setattr(
        "traceincident.evaluation.__main__.OllamaReportGenerator",
        lambda *_args, **_kwargs: generator,
    )
    output = tmp_path / "partial.json"

    assert main(["--cases", str(cases), "--output", str(output)]) == 130

    result = EvaluationResult.model_validate_json(output.read_text())
    assert result.status == "running"
    assert result.total_cases == 2
    assert len(result.results) == 1
    assert not result.passed
    assert result.results[0].report.state == "succeeded"


def test_output_is_saved_before_next_generation_starts(
    tmp_path: Path,
    payload: dict[str, Any],
    generator: StubReportGenerator,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = write_case(tmp_path, payload)
    output = tmp_path / "checkpoint.json"

    def check_checkpoint() -> None:
        result = EvaluationResult.model_validate_json(output.read_text())
        assert result.status == "running"
        assert result.results == []

    generator.hook = check_checkpoint
    monkeypatch.setattr(
        "traceincident.evaluation.__main__.OllamaReportGenerator",
        lambda *_args, **_kwargs: generator,
    )
    assert main(["--cases", str(cases), "--output", str(output)]) == 0
    assert EvaluationResult.model_validate_json(output.read_text()).status == "completed"
