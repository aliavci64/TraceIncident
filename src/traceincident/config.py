import math
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str = "sqlite:///./data/traceincident.db"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:4b"
    report_timeout_seconds: float = 180
    ollama_request_timeout_seconds: float = 180

    def __post_init__(self) -> None:
        url = urlsplit(self.ollama_base_url)
        port = url.port
        if (
            url.scheme != "http"
            or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None
            or url.password is not None
            or url.path not in {"", "/"}
            or url.query
            or url.fragment
            or (port is not None and not 1 <= port <= 65535)
        ):
            raise ValueError("Ollama must use an HTTP loopback URL without credentials or a path")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", self.ollama_model):
            raise ValueError("Invalid Ollama model name")
        if "cloud" in self.ollama_model.lower():
            raise ValueError("Cloud models are not supported")
        if (
            not math.isfinite(self.report_timeout_seconds)
            or not 0 < self.report_timeout_seconds <= 300
        ):
            raise ValueError("Report timeout must be between 0 and 300 seconds")
        if (
            not math.isfinite(self.ollama_request_timeout_seconds)
            or not 0 < self.ollama_request_timeout_seconds <= 300
        ):
            raise ValueError("Ollama request timeout must be between 0 and 300 seconds")

    @classmethod
    def from_env(cls) -> "Settings":
        defaults = cls()
        return cls(
            database_url=os.environ.get("TRACEINCIDENT_DATABASE_URL", defaults.database_url),
            ollama_base_url=os.environ.get(
                "TRACEINCIDENT_OLLAMA_BASE_URL", defaults.ollama_base_url
            ),
            ollama_model=os.environ.get("TRACEINCIDENT_OLLAMA_MODEL", defaults.ollama_model),
            report_timeout_seconds=float(
                os.environ.get("TRACEINCIDENT_REPORT_TIMEOUT_SECONDS", "180")
            ),
            ollama_request_timeout_seconds=float(
                os.environ.get("TRACEINCIDENT_OLLAMA_REQUEST_TIMEOUT_SECONDS", "180")
            ),
        )
