import json
from collections.abc import Callable, Sequence
from typing import Any

from traceincident.domain.reports import (
    ChatMessage,
    Generation,
    GenerationFailure,
    ModelGenerationError,
)

VALID_REPORT = {
    "outcome": "hypotheses",
    "findings": [{"statement": "A payment request timed out.", "event_ids": ["E003"]}],
    "hypotheses": [
        {
            "statement": "Payment-provider latency may contribute to checkout failures.",
            "event_ids": ["E003"],
            "next_check": "Compare provider latency with the affected request trace.",
        }
    ],
    "missing_evidence": ["Provider-side latency metrics."],
    "next_steps": ["Collect the affected request trace."],
}


class StubReportGenerator:
    name = "test-double"
    model = "offline-fixture"

    def __init__(self) -> None:
        self.content = json.dumps(VALID_REPORT)
        self.failure: GenerationFailure | None = None
        self.calls: list[tuple[ChatMessage, ...]] = []
        self.hook: Callable[[], None] | None = None

    def generate(self, messages: Sequence[ChatMessage]) -> Generation:
        self.calls.append(tuple(messages))
        if self.hook:
            self.hook()
        if self.failure:
            raise ModelGenerationError(self.failure)
        return Generation(
            content=self.content,
            model=self.model,
            model_digest="0" * 64,
            input_tokens=100,
            output_tokens=80,
        )


def model_tags(**updates: Any) -> dict[str, Any]:
    return {"models": [{"name": "fixture:latest", "digest": "a" * 64, **updates}]}


def chat_reply(**updates: Any) -> dict[str, Any]:
    return {
        "model": "fixture:latest",
        "message": {"role": "assistant", "content": json.dumps(VALID_REPORT)},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 100,
        "eval_count": 80,
        **updates,
    }
