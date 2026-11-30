from collections.abc import Sequence
from dataclasses import asdict
from typing import Any, Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from traceincident.domain.reports import (
    ChatMessage,
    Generation,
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

    def __init__(self, client: httpx2.Client, model: str) -> None:
        self.client = client
        self.model = model if ":" in model.rsplit("/", 1)[-1] else model + ":latest"

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> bytes:
        try:
            with self.client.stream(method, path, json=payload) as response:
                if response.status_code == 404:
                    raise ModelGenerationError(GenerationFailure.MODEL_NOT_INSTALLED)
                if not response.is_success:
                    raise ModelGenerationError(GenerationFailure.INVALID_RESPONSE)
                chunks = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise ModelGenerationError(GenerationFailure.INVALID_RESPONSE)
                    chunks.append(chunk)
                return b"".join(chunks)
        except httpx2.TimeoutException as error:
            raise ModelGenerationError(GenerationFailure.TIMEOUT) from error
        except httpx2.RequestError as error:
            raise ModelGenerationError(GenerationFailure.UNAVAILABLE) from error

    def generate(self, messages: Sequence[ChatMessage]) -> Generation:
        try:
            available = LocalModels.model_validate_json(self._request("GET", "/api/tags"))
            selected = next((item for item in available.models if item.name == self.model), None)
            if selected is None:
                raise ModelGenerationError(GenerationFailure.MODEL_NOT_INSTALLED)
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
            reply = ChatReply.model_validate_json(self._request("POST", "/api/chat", payload))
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
        except ValidationError as error:
            raise ModelGenerationError(GenerationFailure.INVALID_RESPONSE) from error
