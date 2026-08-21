import json
from typing import Literal

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from corpusdelta.core.config import get_settings
from corpusdelta.services.analysis_llm import (
    AnalysisConfigurationError,
    AnalysisInputTooLargeError,
    AnalysisMessage,
    AnalysisModelUnavailableError,
    AnalysisResponseError,
    AnalysisStructuredOutputError,
    OllamaAnalysisClient,
    TransientAnalysisLLMError,
)
from corpusdelta.services.ollama_models import ResolvedModel


class SmokeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    status: Literal["ready"]


def test_structured_chat_uses_schema_thinking_limits_and_metrics() -> None:
    requests: list[httpx.Request] = []
    digest = "a" * 64

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "gpt-oss:20b", "digest": digest}]},
            )

        payload = json.loads(request.content)
        assert payload["model"] == "gpt-oss:20b"
        assert payload["stream"] is False
        assert payload["think"] == "medium"
        assert payload["options"] == {
            "temperature": 0.0,
            "num_predict": 321,
            "num_ctx": 32768,
        }
        assert payload["messages"] == [
            {"role": "system", "content": "Use only supplied evidence."},
            {"role": "user", "content": "Return the smoke result."},
        ]
        assert payload["format"] == SmokeOutput.model_json_schema()
        return httpx.Response(
            200,
            json={
                "model": "gpt-oss:20b",
                "message": {
                    "role": "assistant",
                    "thinking": "do not persist this",
                    "content": '{"schema_version":1,"status":"ready"}',
                },
                "done": True,
                "done_reason": "stop",
                "total_duration": 1_000,
                "load_duration": 100,
                "prompt_eval_count": 12,
                "prompt_eval_duration": 200,
                "eval_count": 7,
                "eval_duration": 300,
            },
        )

    client = OllamaAnalysisClient(get_settings(), httpx.MockTransport(handler))
    model = client.resolve_model()
    result = client.chat_structured(
        [
            AnalysisMessage(role="system", content="Use only supplied evidence."),
            AnalysisMessage(role="user", content="Return the smoke result."),
        ],
        model=model,
        output_type=SmokeOutput,
        max_output_tokens=321,
    )
    client.close()

    assert result.output == SmokeOutput(schema_version=1, status="ready")
    assert result.model.digest == digest
    assert result.metrics.prompt_tokens == 12
    assert result.metrics.output_tokens == 7
    assert result.metrics.done_reason == "stop"
    assert len(requests) == 2


def test_invalid_structured_output_is_rejected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": "gpt-oss:20b", "digest": "a" * 64}]}
            )
        return httpx.Response(
            200,
            json={
                "model": "gpt-oss:20b",
                "message": {"role": "assistant", "content": '{"status":"not-ready"}'},
                "done": True,
                "done_reason": "stop",
            },
        )

    client = OllamaAnalysisClient(get_settings(), httpx.MockTransport(handler))
    model = client.resolve_model()
    with pytest.raises(AnalysisStructuredOutputError):
        client.chat_structured(
            [AnalysisMessage(role="user", content="Return JSON")],
            model=model,
            output_type=SmokeOutput,
            max_output_tokens=100,
        )
    client.close()


def test_analysis_transport_error_classification() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(404, text="model not found")
        raise AssertionError("unexpected request")

    client = OllamaAnalysisClient(get_settings(), httpx.MockTransport(handler))
    with pytest.raises(AnalysisModelUnavailableError):
        client.resolve_model()
    client.close()

    model = ResolvedModel("gpt-oss:20b", "gpt-oss:20b", "a" * 64)

    def context_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="input exceeds context window")

    client = OllamaAnalysisClient(get_settings(), httpx.MockTransport(context_handler))
    with pytest.raises(AnalysisInputTooLargeError):
        client.chat_structured(
            [AnalysisMessage(role="user", content="large packet")],
            model=model,
            output_type=SmokeOutput,
            max_output_tokens=100,
        )
    client.close()


def test_transient_failure_and_invalid_response_are_typed() -> None:
    def transient_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="busy")

    client = OllamaAnalysisClient(get_settings(), httpx.MockTransport(transient_handler))
    with pytest.raises(TransientAnalysisLLMError):
        client.resolve_model()
    client.close()

    def bad_response_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": "not-a-list"})

    client = OllamaAnalysisClient(get_settings(), httpx.MockTransport(bad_response_handler))
    with pytest.raises(AnalysisResponseError):
        client.resolve_model()
    client.close()


def test_gpt_oss_rejects_disabled_thinking() -> None:
    settings = get_settings().model_copy(update={"analysis_think_level": "false"})
    model = ResolvedModel("gpt-oss:20b", "gpt-oss:20b", "a" * 64)
    client = OllamaAnalysisClient(
        settings, httpx.MockTransport(lambda request: httpx.Response(500))
    )

    with pytest.raises(AnalysisConfigurationError, match="GPT-OSS"):
        client.chat_structured(
            [AnalysisMessage(role="user", content="Return JSON")],
            model=model,
            output_type=SmokeOutput,
            max_output_tokens=100,
        )
    client.close()


def test_structured_chat_accepts_explicit_output_schema() -> None:
    explicit_schema = {
        "type": "object",
        "properties": {"status": {"const": "ready"}},
        "required": ["status"],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["format"] == explicit_schema
        return httpx.Response(
            200,
            json={
                "model": "gpt-oss:20b",
                "message": {
                    "role": "assistant",
                    "content": '{"schema_version":1,"status":"ready"}',
                },
                "done": True,
                "done_reason": "stop",
            },
        )

    model = ResolvedModel("gpt-oss:20b", "gpt-oss:20b", "a" * 64)
    client = OllamaAnalysisClient(get_settings(), httpx.MockTransport(handler))
    result = client.chat_structured(
        [AnalysisMessage(role="user", content="Return JSON")],
        model=model,
        output_type=SmokeOutput,
        max_output_tokens=100,
        output_schema=explicit_schema,
    )
    client.close()

    assert result.output.status == "ready"
