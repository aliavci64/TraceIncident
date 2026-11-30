import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from tests.fakes import VALID_REPORT
from traceincident.domain.reports import ChatMessage, GenerationFailure, ModelGenerationError
from traceincident.providers.ollama import MAX_RESPONSE_BYTES, OllamaReportGenerator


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


def run_generator(
    handler: Callable[[httpx2.Request], httpx2.Response], model: str = "fixture:latest"
) -> Any:
    transport = httpx2.MockTransport(handler)
    with httpx2.Client(base_url="http://127.0.0.1:11434", transport=transport) as client:
        return OllamaReportGenerator(client, model).generate([ChatMessage("user", "Evidence")])


def test_local_generation_uses_schema_and_bounded_options() -> None:
    requests = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if request.url.path == "/api/tags":
            return httpx2.Response(200, json=model_tags())
        data = json.loads(request.content)
        assert data["stream"] is False
        assert data["think"] is False
        assert data["options"] == {"temperature": 0, "num_ctx": 32768, "num_predict": 2048}
        assert data["format"]["additionalProperties"] is False
        assert data["messages"] == [{"role": "user", "content": "Evidence"}]
        return httpx2.Response(200, json=chat_reply())

    result = run_generator(handler, model="fixture")
    assert result.model == "fixture:latest"
    assert result.model_digest == "a" * 64
    assert result.input_tokens == 100
    assert result.output_tokens == 80
    assert len(requests) == 2


@pytest.mark.parametrize(
    "tags",
    [
        {"models": []},
        {"models": [{"name": "different:latest", "digest": "b" * 64}]},
    ],
)
def test_missing_model_is_not_automatically_downloaded(tags: dict[str, Any]) -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.path)
        return httpx2.Response(200, json=tags)

    with pytest.raises(ModelGenerationError) as error:
        run_generator(handler)
    assert error.value.code == GenerationFailure.MODEL_NOT_INSTALLED
    assert calls == ["/api/tags"]


@pytest.mark.parametrize("field", ["remote_host", "remote_model"])
def test_remote_model_is_rejected_before_generation(field: str) -> None:
    paths = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        paths.append(request.url.path)
        return httpx2.Response(200, json=model_tags(**{field: "remote"}))

    with pytest.raises(ModelGenerationError) as error:
        run_generator(handler)
    assert error.value.code == GenerationFailure.REMOTE_MODEL_BLOCKED
    assert paths == ["/api/tags"]


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (httpx2.ConnectError, GenerationFailure.UNAVAILABLE),
        (httpx2.ReadTimeout, GenerationFailure.TIMEOUT),
    ],
)
def test_transport_errors_are_classified(exception: Any, expected: GenerationFailure) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise exception("Synthetic provider error", request=request)

    with pytest.raises(ModelGenerationError) as error:
        run_generator(handler)
    assert error.value.code == expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (404, GenerationFailure.MODEL_NOT_INSTALLED),
        (500, GenerationFailure.INVALID_RESPONSE),
        (302, GenerationFailure.INVALID_RESPONSE),
    ],
)
def test_http_errors_are_classified_without_redirects(
    status: int, expected: GenerationFailure
) -> None:
    paths = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        paths.append(request.url.path)
        return httpx2.Response(status, headers={"Location": "https://example.com"})

    with pytest.raises(ModelGenerationError) as error:
        run_generator(handler)
    assert error.value.code == expected
    assert paths == ["/api/tags"]


@pytest.mark.parametrize("content", [b"not-json", b"{}", b"x" * (MAX_RESPONSE_BYTES + 1)])
def test_invalid_or_oversized_response_is_rejected(content: bytes) -> None:
    with pytest.raises(ModelGenerationError) as error:
        run_generator(lambda request: httpx2.Response(200, content=content))
    assert error.value.code == GenerationFailure.INVALID_RESPONSE


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"done": False}, GenerationFailure.INVALID_RESPONSE),
        ({"message": {"role": "user", "content": "{}"}}, GenerationFailure.INVALID_RESPONSE),
        ({"prompt_eval_count": -1}, GenerationFailure.INVALID_RESPONSE),
        ({"eval_count": "80"}, GenerationFailure.INVALID_RESPONSE),
        ({"model": "different:latest"}, GenerationFailure.INVALID_RESPONSE),
        ({"done_reason": "length"}, GenerationFailure.OUTPUT_TRUNCATED),
        ({"remote_host": "https://example.com"}, GenerationFailure.REMOTE_MODEL_BLOCKED),
        ({"remote_model": "remote"}, GenerationFailure.REMOTE_MODEL_BLOCKED),
    ],
)
def test_invalid_chat_envelopes_are_rejected(
    changes: dict[str, Any], expected: GenerationFailure
) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        data = model_tags() if request.url.path == "/api/tags" else chat_reply(**changes)
        return httpx2.Response(200, json=data)

    with pytest.raises(ModelGenerationError) as error:
        run_generator(handler)
    assert error.value.code == expected


def test_missing_token_counts_are_unknown_instead_of_zero() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        data = (
            model_tags()
            if request.url.path == "/api/tags"
            else chat_reply(prompt_eval_count=None, eval_count=None)
        )
        return httpx2.Response(200, json=data)

    result = run_generator(handler)
    assert result.input_tokens is None
    assert result.output_tokens is None
