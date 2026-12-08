import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from tests.fakes import chat_reply, model_tags
from traceincident.domain.reports import ChatMessage, GenerationFailure, ModelGenerationError
from traceincident.providers.ollama import MAX_RESPONSE_BYTES, OllamaReportGenerator


def run_generator(
    handler: Callable[[httpx2.Request], httpx2.Response], model: str = "fixture:latest"
) -> Any:
    transport = httpx2.MockTransport(handler)
    return OllamaReportGenerator(model, transport=transport).generate(
        [ChatMessage("user", "Evidence")]
    )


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


def test_truncated_output_preserves_available_diagnostics() -> None:
    partial = '{"outcome":"hypotheses",'

    def handler(request: httpx2.Request) -> httpx2.Response:
        data = (
            model_tags()
            if request.url.path == "/api/tags"
            else chat_reply(done_reason="length", message={"role": "assistant", "content": partial})
        )
        return httpx2.Response(200, json=data)

    with pytest.raises(ModelGenerationError) as error:
        run_generator(handler)
    diagnostics = error.value.diagnostics
    assert diagnostics is not None
    assert diagnostics.raw_output == partial
    assert diagnostics.model_digest == "a" * 64
    assert diagnostics.input_tokens == 100
    assert diagnostics.output_tokens == 80


def test_total_deadline_covers_preflight_and_generation() -> None:
    paths = []
    cancelled = []

    async def handler(request: httpx2.Request) -> httpx2.Response:
        paths.append(request.url.path)
        try:
            await asyncio.sleep(0.06)
        except asyncio.CancelledError:
            cancelled.append(request.url.path)
            raise
        return httpx2.Response(
            200, json=model_tags() if request.url.path == "/api/tags" else chat_reply()
        )

    generator = OllamaReportGenerator(
        "fixture:latest", timeout_seconds=0.1, transport=httpx2.MockTransport(handler)
    )
    with pytest.raises(ModelGenerationError) as error:
        generator.generate([ChatMessage("user", "Evidence")])
    assert error.value.code == GenerationFailure.TIMEOUT
    assert paths == ["/api/tags", "/api/chat"]
    assert cancelled == ["/api/chat"]
    assert error.value.diagnostics.model_digest == "a" * 64


def test_deadline_cancels_slow_response_stream_and_closes_it() -> None:
    closed = []

    class SlowStream(httpx2.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"model":'
            await asyncio.sleep(1)
            yield b'"fixture:latest"}'

        async def aclose(self) -> None:
            closed.append(True)

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/tags":
            return httpx2.Response(200, json=model_tags())
        return httpx2.Response(200, stream=SlowStream())

    generator = OllamaReportGenerator(
        "fixture:latest", timeout_seconds=0.05, transport=httpx2.MockTransport(handler)
    )
    with pytest.raises(ModelGenerationError) as error:
        generator.generate([ChatMessage("user", "Evidence")])
    assert error.value.code == GenerationFailure.TIMEOUT
    assert closed == [True]


def test_invalid_chat_envelope_retains_bounded_response() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return (
            httpx2.Response(200, json=model_tags())
            if request.url.path == "/api/tags"
            else httpx2.Response(200, content=b"not-json")
        )

    with pytest.raises(ModelGenerationError) as error:
        run_generator(handler)
    assert error.value.code == GenerationFailure.INVALID_RESPONSE
    assert error.value.diagnostics.raw_output == "not-json"
