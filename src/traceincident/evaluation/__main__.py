import argparse
import sys
from pathlib import Path

from traceincident.config import Settings
from traceincident.domain.reports import ReportInputError
from traceincident.evaluation.output import EvaluationWriter
from traceincident.evaluation.runner import evaluate, load_cases
from traceincident.providers.ollama import OllamaReportGenerator


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate incident reports with a local model.")
    parser.add_argument("--cases", type=Path, default=Path("evals/cases"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.cases)
        settings = Settings.from_env()
        if args.output.exists():
            raise FileExistsError(f"Output already exists: {args.output}")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        print(f"Evaluating {len(cases)} cases with {settings.ollama_model}...", flush=True)
        generator = OllamaReportGenerator(
            settings.ollama_model,
            base_url=settings.ollama_base_url,
            timeout_seconds=settings.report_timeout_seconds,
            request_timeout_seconds=settings.ollama_request_timeout_seconds,
        )
        result = evaluate(cases, generator, checkpoint=EvaluationWriter(args.output))
    except (ValueError, OSError, ReportInputError) as error:
        print(f"Evaluation could not run: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"Evaluation interrupted; completed cases remain in {args.output}", file=sys.stderr)
        return 130

    for case in result.results:
        status = "PASS" if case.passed else "FAIL"
        print(f"{status} {case.case_id}: automated checks; human review pending")
    print(f"Results: {args.output}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
