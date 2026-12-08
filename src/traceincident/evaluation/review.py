import argparse
import sys
from pathlib import Path
from typing import Literal

from traceincident.evaluation.output import EvaluationWriter
from traceincident.evaluation.schemas import CaseResult, EvaluationResult


def record_review(
    result: EvaluationResult,
    case_id: str,
    verdict: Literal["accepted", "rejected"],
    notes: str,
) -> EvaluationResult:
    if not notes.strip():
        raise ValueError("Review notes must explain the decision")
    reviewed = result.model_copy(deep=True)
    reviewed.schema_version = "evaluation.v2"
    index = next(
        (index for index, case in enumerate(reviewed.results) if case.case_id == case_id), None
    )
    if index is None:
        raise ValueError(f"Case not found in results: {case_id}")
    reviewed.results[index] = CaseResult.model_validate(
        {
            **reviewed.results[index].model_dump(),
            "review_status": verdict,
            "review_notes": notes.strip(),
        }
    )
    return reviewed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a human review of an evaluated report.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--verdict", choices=["accepted", "rejected"], required=True)
    parser.add_argument("--notes", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = EvaluationResult.model_validate_json(args.input.read_text(encoding="utf-8"))
        reviewed = record_review(result, args.case, args.verdict, args.notes)
        EvaluationWriter(args.output)(reviewed)
    except (ValueError, OSError) as error:
        print(f"Review could not be saved: {error}", file=sys.stderr)
        return 2
    print(f"Review saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
