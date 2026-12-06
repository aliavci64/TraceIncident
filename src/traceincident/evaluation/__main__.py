import argparse
import sys
from pathlib import Path

import httpx2

from traceincident.config import Settings
from traceincident.domain.reports import ReportInputError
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
        with httpx2.Client(
            base_url=settings.ollama_base_url,
            timeout=httpx2.Timeout(settings.report_timeout_seconds, connect=3),
            trust_env=False,
            follow_redirects=False,
        ) as client:
            result = evaluate(cases, OllamaReportGenerator(client, settings.ollama_model))
        with args.output.open("x", encoding="utf-8") as output:
            output.write(result.model_dump_json(indent=2) + "\n")
    except (ValueError, OSError, ReportInputError) as error:
        print(f"Evaluation could not run: {error}", file=sys.stderr)
        return 2

    for case in result.results:
        status = "PASS" if case.passed else "FAIL"
        print(f"{status} {case.case_id}: automated checks; human review pending")
    print(f"Results: {args.output}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
