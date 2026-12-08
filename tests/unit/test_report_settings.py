import math

import pytest

from traceincident.config import Settings


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com",
        "http://192.168.1.10:11434",
        "http://user:password@localhost:11434",
        "http://localhost:11434/api",
        "http://localhost:11434?key=value",
        "http://localhost:11434/#fragment",
        "http://localhost:0",
        "http://localhost:bad",
    ],
)
def test_ollama_must_be_a_local_endpoint(url: str) -> None:
    with pytest.raises(ValueError):
        Settings(ollama_base_url=url)


@pytest.mark.parametrize("model", ["", "qwen3.5:4b-cloud", "bad model", "x" * 257])
def test_invalid_or_cloud_model_is_rejected(model: str) -> None:
    with pytest.raises(ValueError):
        Settings(ollama_model=model)


@pytest.mark.parametrize("timeout", [0, -1, 301, math.nan, math.inf])
def test_invalid_timeout_is_rejected(timeout: float) -> None:
    with pytest.raises(ValueError):
        Settings(report_timeout_seconds=timeout)


def test_local_model_configuration_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRACEINCIDENT_OLLAMA_BASE_URL", "http://localhost:11435/")
    monkeypatch.setenv("TRACEINCIDENT_OLLAMA_MODEL", "fixture:latest")
    monkeypatch.setenv("TRACEINCIDENT_REPORT_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("TRACEINCIDENT_OLLAMA_REQUEST_TIMEOUT_SECONDS", "12")
    settings = Settings.from_env()
    assert settings.ollama_base_url == "http://localhost:11435/"
    assert settings.ollama_model == "fixture:latest"
    assert settings.report_timeout_seconds == 30
    assert settings.ollama_request_timeout_seconds == 12


@pytest.mark.parametrize("timeout", [0, -1, 301, math.nan, math.inf])
def test_invalid_request_timeout_is_rejected(timeout: float) -> None:
    with pytest.raises(ValueError):
        Settings(ollama_request_timeout_seconds=timeout)
