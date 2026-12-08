import asyncio
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any, Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from traceincident.domain.reports import (
    ChatMessage,
    Generation,
    GenerationDiagnostics,
    GenerationFailure,
    ModelGenerationError,
)
from traceincident.reporting.schema import ReportDocument

MAX_RESPONSE_BYTES = 131072


class LocalModel(BaseModel):
    name: str
    digest: str = Field(min_length=1, max_length=128)
    remote_host: str | None = None
    remote_model: str | None = None


class LocalModels(BaseModel):
    models: list[LocalModel]


class ReplyMessage(BaseModel):
    role: Literal["assistant"]
    content: str


class ChatReply(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model: str = Field(min_length=1, max_length=256)
    message: ReplyMessage
    done: Literal[True]
    done_reason: str
    prompt_eval_count: int | None = Field(default=None, ge=0, strict=True)
    eval_count: int | None = Field(default=None, ge=0, strict=True)
    remote_host: str | None = None
    remote_model: str | None = None


class OllamaReportGenerator:
    name = "ollama"

    def __init__(
        self,
        model: str,
        *,
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 180,
        request_timeout_seconds: float = 180,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model if ":" in model.rsplit("/", 1)[-1] else model + ":latest"
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds
        self.request_timeout_seconds = request_timeout_seconds
        self.transport = transport

    async def _request(
        self,
        client: httpx2.AsyncClient,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> bytes:
        async with client.stream(method, path, json=payload) as response:
            if response.status_code == 404:
                raise ModelGenerationError(GenerationFailure.MODEL_NOT_INSTALLED)
            if not response.is_success:
                raise ModelGenerationError(GenerationFailure.INVALID_RESPONSE)
            chunks = []
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_RESPONSE_BYTES:
                    raise ModelGenerationError(GenerationFailure.INVALID_RESPONSE)
                chunks.append(chunk)
            return b"".join(chunks)

    def generate(self, messages: Sequence[ChatMessage]) -> Generation:
        return asyncio.run(self._generate(messages))

    async def _generate(self, messages: Sequence[ChatMessage]) -> Generation:
        diagnostics = GenerationDiagnostics(model=self.model)
        try:
            async with asyncio.timeout(self.timeout_seconds):
                async with httpx2.AsyncClient(
                    base_url=self.base_url,
                    timeout=httpx2.Timeout(
                        self.request_timeout_seconds, connect=min(3, self.request_timeout_seconds)
                    ),
                    transport=self.transport,
                    trust_env=False,
                    follow_redirects=False,
                ) as client:
                    available = LocalModels.model_validate_json(
                        await self._request(client, "GET", "/api/tags")
                    )
                    selected = next(
                        (item for item in available.models if item.name == self.model), None
                    )
                    if selected is None:
                        raise ModelGenerationError(GenerationFailure.MODEL_NOT_INSTALLED)
                    diagnostics = GenerationDiagnostics(
                        model=self.model, model_digest=selected.digest
                    )
                    if selected.remote_host or selected.remote_model:
                        raise ModelGenerationError(GenerationFailure.REMOTE_MODEL_BLOCKED)

                    payload = {
                        "model": self.model,
                        "messages": [asdict(message) for message in messages],
                        "format": ReportDocument.model_json_schema(),
                        "stream": False,
                        "think": False,
                        "options": {"temperature": 0, "num_ctx": 32768, "num_predict": 2048},
                    }
                    content = await self._request(client, "POST", "/api/chat", payload)
                    diagnostics = GenerationDiagnostics(
                        raw_output=content.decode("utf-8", errors="replace"),
                        model=self.model,
                        model_digest=selected.digest,
                    )
                    reply = ChatReply.model_validate_json(content)
                    diagnostics = GenerationDiagnostics(
                        raw_output=reply.message.content,
                        model=reply.model,
                        model_digest=selected.digest,
                        input_tokens=reply.prompt_eval_count,
                        output_tokens=reply.eval_count,
                    )
                    if reply.remote_host or reply.remote_model:
                        raise ModelGenerationError(GenerationFailure.REMOTE_MODEL_BLOCKED)
                    if reply.model != selected.name:
                        raise ModelGenerationError(GenerationFailure.INVALID_RESPONSE)
                    if reply.done_reason != "stop":
                        raise ModelGenerationError(GenerationFailure.OUTPUT_TRUNCATED)
                    return Generation(
                        content=reply.message.content,
                        model=reply.model,
                        model_digest=selected.digest,
                        input_tokens=reply.prompt_eval_count,
                        output_tokens=reply.eval_count,
                    )
        except (TimeoutError, httpx2.TimeoutException) as error:
            raise ModelGenerationError(GenerationFailure.TIMEOUT, diagnostics) from error
        except httpx2.RequestError as error:
            raise ModelGenerationError(GenerationFailure.UNAVAILABLE, diagnostics) from error
        except ValidationError as error:
            raise ModelGenerationError(GenerationFailure.INVALID_RESPONSE, diagnostics) from error
        except ModelGenerationError as error:
            raise ModelGenerationError(error.code, diagnostics) from error
