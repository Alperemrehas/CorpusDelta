import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Self

import httpx
from pydantic import BaseModel, ValidationError

from corpusdelta.core.config import Settings
from corpusdelta.services.ollama_models import (
    OllamaModelAmbiguousError,
    OllamaModelDigestError,
    OllamaModelListError,
    OllamaModelNameError,
    OllamaModelUnavailableError,
    ResolvedModel,
    canonical_model_name,
    resolve_model_from_tags,
)


class AnalysisLLMError(RuntimeError):
    pass


class AnalysisConfigurationError(AnalysisLLMError):
    pass


class AnalysisModelUnavailableError(AnalysisLLMError):
    pass


class AnalysisModelAmbiguousError(AnalysisLLMError):
    pass


class AnalysisInputTooLargeError(AnalysisLLMError):
    pass


class AnalysisResponseError(AnalysisLLMError):
    pass


class AnalysisStructuredOutputError(AnalysisLLMError):
    pass


class AnalysisOutputTruncatedError(AnalysisStructuredOutputError):
    pass


class TransientAnalysisLLMError(AnalysisLLMError):
    pass


@dataclass(frozen=True)
class AnalysisMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class AnalysisGenerationMetrics:
    prompt_tokens: int | None
    output_tokens: int | None
    total_duration_ns: int | None
    load_duration_ns: int | None
    prompt_eval_duration_ns: int | None
    eval_duration_ns: int | None
    done_reason: str | None


@dataclass(frozen=True)
class StructuredAnalysisResult[OutputT: BaseModel]:
    model: ResolvedModel
    output: OutputT
    metrics: AnalysisGenerationMetrics


class OllamaAnalysisClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        timeout = httpx.Timeout(
            connect=settings.analysis_connect_timeout_seconds,
            read=settings.analysis_read_timeout_seconds,
            write=settings.analysis_read_timeout_seconds,
            pool=settings.analysis_connect_timeout_seconds,
        )
        self._client = httpx.Client(
            base_url=settings.ollama_base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    def resolve_model(self) -> ResolvedModel:
        response = self._request("GET", "/api/tags")
        try:
            body = response.json()
        except ValueError as error:
            raise AnalysisResponseError("Ollama returned an invalid model list") from error

        try:
            return resolve_model_from_tags(body, requested=self.settings.ollama_analysis_model)
        except OllamaModelNameError as error:
            raise AnalysisConfigurationError("Analysis model cannot be empty") from error
        except OllamaModelUnavailableError as error:
            raise AnalysisModelUnavailableError(str(error)) from error
        except OllamaModelAmbiguousError as error:
            raise AnalysisModelAmbiguousError(str(error)) from error
        except (OllamaModelDigestError, OllamaModelListError) as error:
            raise AnalysisResponseError(str(error)) from error

    def chat_structured[OutputT: BaseModel](
        self,
        messages: Sequence[AnalysisMessage],
        *,
        model: ResolvedModel,
        output_type: type[OutputT],
        max_output_tokens: int,
        output_schema: dict[str, Any] | None = None,
        think_level: Literal["false", "low", "medium", "high"] | None = None,
    ) -> StructuredAnalysisResult[OutputT]:
        if not messages or any(not message.content.strip() for message in messages):
            raise AnalysisConfigurationError("Analysis messages cannot be empty")
        if max_output_tokens <= 0:
            raise AnalysisConfigurationError("Analysis output token limit must be positive")

        think = self._think_value(model, override=think_level)
        response = self._request(
            "POST",
            "/api/chat",
            json={
                "model": model.canonical_name,
                "messages": [
                    {"role": message.role, "content": message.content} for message in messages
                ],
                "stream": False,
                "format": output_schema or output_type.model_json_schema(),
                "think": think,
                "options": {
                    "temperature": self.settings.analysis_temperature,
                    "num_predict": max_output_tokens,
                    "num_ctx": self.settings.analysis_context_window,
                },
            },
        )
        return self._parse_structured_response(response, model=model, output_type=output_type)

    def _parse_structured_response[OutputT: BaseModel](
        self,
        response: httpx.Response,
        *,
        model: ResolvedModel,
        output_type: type[OutputT],
    ) -> StructuredAnalysisResult[OutputT]:
        try:
            body = response.json()
        except ValueError as error:
            raise AnalysisResponseError("Ollama returned an invalid chat response") from error
        if not isinstance(body, dict):
            raise AnalysisResponseError("Ollama returned an invalid chat response")

        returned_model_raw = body.get("model")
        if not isinstance(returned_model_raw, str):
            raise AnalysisResponseError("Ollama chat response is missing its model")
        try:
            returned_model = canonical_model_name(returned_model_raw)
        except OllamaModelNameError as error:
            raise AnalysisResponseError("Ollama chat response has an invalid model") from error
        if returned_model != model.canonical_name:
            raise AnalysisResponseError("Ollama returned analysis from an unexpected model")

        if body.get("done") is not True:
            raise AnalysisResponseError("Ollama returned an incomplete non-streaming response")
        done_reason = body.get("done_reason")
        if done_reason is not None and not isinstance(done_reason, str):
            raise AnalysisResponseError("Ollama returned an invalid completion reason")
        if done_reason in {"length", "max_tokens"}:
            raise AnalysisOutputTruncatedError("Ollama analysis output reached its token limit")

        message = body.get("message")
        if not isinstance(message, dict):
            raise AnalysisResponseError("Ollama chat response is missing its message")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise AnalysisStructuredOutputError("Ollama returned empty structured analysis content")

        try:
            output = output_type.model_validate_json(content)
        except (ValidationError, ValueError) as error:
            raise AnalysisStructuredOutputError(
                "Ollama returned invalid structured analysis output"
            ) from error

        metrics = AnalysisGenerationMetrics(
            prompt_tokens=self._optional_nonnegative_int(body, "prompt_eval_count"),
            output_tokens=self._optional_nonnegative_int(body, "eval_count"),
            total_duration_ns=self._optional_nonnegative_int(body, "total_duration"),
            load_duration_ns=self._optional_nonnegative_int(body, "load_duration"),
            prompt_eval_duration_ns=self._optional_nonnegative_int(body, "prompt_eval_duration"),
            eval_duration_ns=self._optional_nonnegative_int(body, "eval_duration"),
            done_reason=done_reason,
        )
        return StructuredAnalysisResult(model=model, output=output, metrics=metrics)

    def _think_value(
        self,
        model: ResolvedModel,
        *,
        override: Literal["false", "low", "medium", "high"] | None = None,
    ) -> bool | str:
        level = override or self.settings.analysis_think_level
        if model.canonical_name.startswith("gpt-oss:"):
            if level == "false":
                raise AnalysisConfigurationError(
                    "GPT-OSS requires ANALYSIS_THINK_LEVEL to be low, medium, or high"
                )
            return level
        if level == "false":
            return False
        return level

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        attempts = self.settings.analysis_http_max_retries + 1
        for attempt in range(attempts):
            try:
                response = self._client.request(method, path, **kwargs)
            except (httpx.TimeoutException, httpx.NetworkError) as error:
                if attempt + 1 == attempts:
                    raise TransientAnalysisLLMError(
                        "Ollama analysis service is unavailable"
                    ) from error
                self._backoff(attempt)
                continue

            if response.status_code == 429 or response.status_code >= 500:
                if attempt + 1 == attempts:
                    raise TransientAnalysisLLMError(
                        "Ollama analysis service is temporarily unavailable"
                    )
                self._backoff(attempt)
                continue
            if response.status_code == 404:
                raise AnalysisModelUnavailableError(
                    "Configured Ollama analysis model is unavailable"
                )

            body_text = response.text.lower()
            if response.status_code == 400 and any(
                marker in body_text
                for marker in (
                    "context window",
                    "context length",
                    "input length",
                    "too long",
                    "too many tokens",
                )
            ):
                raise AnalysisInputTooLargeError("Analysis input exceeds the model context window")
            if response.is_error:
                raise AnalysisResponseError("Ollama rejected the analysis request")
            return response

        raise TransientAnalysisLLMError("Ollama analysis service is unavailable")

    def _backoff(self, attempt: int) -> None:
        time.sleep(self.settings.analysis_http_retry_backoff_seconds * (2**attempt))

    @staticmethod
    def _optional_nonnegative_int(body: dict[str, Any], key: str) -> int | None:
        value = body.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise AnalysisResponseError(f"Ollama returned invalid {key}")
        return int(value)
