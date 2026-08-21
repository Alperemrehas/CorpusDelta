import hashlib
import json
import math
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx

from corpusdelta.core.config import Settings
from corpusdelta.services.ollama_models import (
    OllamaModelAmbiguousError,
    OllamaModelDigestError,
    OllamaModelListError,
    OllamaModelNameError,
    OllamaModelUnavailableError,
    resolve_model_from_tags,
)
from corpusdelta.services.ollama_models import (
    ResolvedModel as ResolvedModel,
)
from corpusdelta.services.ollama_models import (
    canonical_model_name as _canonical_model_name,
)


class EmbeddingError(RuntimeError):
    pass


class EmbeddingConfigurationError(EmbeddingError):
    pass


class EmbeddingModelUnavailableError(EmbeddingError):
    pass


class EmbeddingInputTooLargeError(EmbeddingError):
    pass


class EmbeddingResponseError(EmbeddingError):
    pass


class EmbeddingDimensionMismatchError(EmbeddingError):
    pass


class TransientEmbeddingError(EmbeddingError):
    pass


class InputKind(StrEnum):
    DOCUMENT = "document"
    QUERY = "query"


@dataclass(frozen=True)
class EmbeddingBatch:
    model: ResolvedModel
    embeddings: list[list[float]]


def canonical_model_name(name: str) -> str:
    try:
        return _canonical_model_name(name)
    except OllamaModelNameError as error:
        raise EmbeddingConfigurationError("Embedding model cannot be empty") from error


def canonical_fingerprint(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def source_fingerprint(*, title: str, contextualized_text: str, version: int) -> str:
    return canonical_fingerprint(
        {"version": version, "title": title, "contextualized_text": contextualized_text}
    )


def configuration_fingerprint(settings: Settings, model: ResolvedModel) -> str:
    return canonical_fingerprint(
        {
            "version": settings.embedding_input_format_version,
            "model": model.canonical_name,
            "model_digest": model.digest,
            "dimension": settings.embedding_dimension,
            "document_template": settings.embedding_document_template,
        }
    )


def render_document_input(settings: Settings, *, title: str, text: str) -> str:
    return settings.embedding_document_template.format(title=title, text=text)


def render_query_input(settings: Settings, *, query: str) -> str:
    return settings.embedding_query_template.format(query=query)


class OllamaEmbeddingClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        timeout = httpx.Timeout(
            connect=settings.embedding_connect_timeout_seconds,
            read=settings.embedding_read_timeout_seconds,
            write=settings.embedding_read_timeout_seconds,
            pool=settings.embedding_connect_timeout_seconds,
        )
        self._client = httpx.Client(
            base_url=settings.ollama_base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def resolve_model(self) -> ResolvedModel:
        response = self._request("GET", "/api/tags")
        try:
            body = response.json()
        except ValueError as error:
            raise EmbeddingResponseError("Ollama returned an invalid model list") from error
        try:
            return resolve_model_from_tags(body, requested=self.settings.ollama_embedding_model)
        except OllamaModelNameError as error:
            raise EmbeddingConfigurationError("Embedding model cannot be empty") from error
        except (OllamaModelUnavailableError, OllamaModelAmbiguousError) as error:
            raise EmbeddingModelUnavailableError(str(error)) from error
        except (OllamaModelDigestError, OllamaModelListError) as error:
            raise EmbeddingResponseError(str(error)) from error

    def embed(self, texts: Sequence[str], *, model: ResolvedModel) -> EmbeddingBatch:
        if not texts or any(not text for text in texts):
            raise EmbeddingConfigurationError("Embedding input cannot be empty")
        response = self._request(
            "POST",
            "/api/embed",
            json={
                "model": model.canonical_name,
                "input": list(texts),
                "truncate": False,
                "dimensions": self.settings.embedding_dimension,
            },
        )
        try:
            body = response.json()
            returned_model = canonical_model_name(body["model"])
            embeddings = body["embeddings"]
        except (ValueError, KeyError, TypeError) as error:
            raise EmbeddingResponseError("Ollama returned an invalid embedding response") from error
        if returned_model != model.canonical_name:
            raise EmbeddingResponseError("Ollama returned embeddings from an unexpected model")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise EmbeddingResponseError("Ollama returned an unexpected embedding count")

        validated: list[list[float]] = []
        for vector in embeddings:
            if not isinstance(vector, list):
                raise EmbeddingResponseError("Ollama returned an invalid embedding vector")
            if len(vector) != self.settings.embedding_dimension:
                raise EmbeddingDimensionMismatchError(
                    "Ollama embedding dimension does not match EMBEDDING_DIMENSION"
                )
            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in vector
            ):
                raise EmbeddingResponseError("Ollama returned non-finite embedding values")
            validated.append([float(value) for value in vector])
        return EmbeddingBatch(model=model, embeddings=validated)

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        attempts = self.settings.embedding_http_max_retries + 1
        for attempt in range(attempts):
            try:
                response = self._client.request(method, path, **kwargs)
            except (httpx.TimeoutException, httpx.NetworkError) as error:
                if attempt + 1 == attempts:
                    raise TransientEmbeddingError("Ollama is unavailable") from error
                self._backoff(attempt)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt + 1 == attempts:
                    raise TransientEmbeddingError("Ollama is temporarily unavailable")
                self._backoff(attempt)
                continue
            if response.status_code == 404:
                raise EmbeddingModelUnavailableError("Configured Ollama model is unavailable")
            body = response.text.lower()
            if response.status_code == 400 and any(
                marker in body for marker in ("truncate", "context window", "input length")
            ):
                raise EmbeddingInputTooLargeError(
                    "Embedding input exceeds the model context window"
                )
            if response.is_error:
                raise EmbeddingResponseError("Ollama rejected the embedding request")
            return response
        raise TransientEmbeddingError("Ollama is unavailable")

    def _backoff(self, attempt: int) -> None:
        time.sleep(self.settings.embedding_http_retry_backoff_seconds * (2**attempt))
