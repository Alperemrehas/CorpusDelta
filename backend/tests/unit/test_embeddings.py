import json

import httpx
import pytest

from corpusdelta.core.config import get_settings
from corpusdelta.services.embeddings import (
    EmbeddingDimensionMismatchError,
    OllamaEmbeddingClient,
    canonical_model_name,
    configuration_fingerprint,
    render_document_input,
    render_query_input,
    source_fingerprint,
)


def test_title_aware_rendering_and_fingerprints() -> None:
    settings = get_settings()
    assert render_document_input(settings, title="Report 2026", text="Evidence") == (
        "title: Report 2026 | text: Evidence"
    )
    assert render_query_input(settings, query="find evidence") == (
        "task: search result | query: find evidence"
    )
    assert source_fingerprint(title="A", contextualized_text="B", version=1) != source_fingerprint(
        title="Changed", contextualized_text="B", version=1
    )


def test_model_resolution_batch_request_and_digest_fingerprint() -> None:
    requests: list[httpx.Request] = []
    digest = "a" * 64

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "embeddinggemma:latest", "digest": digest}]},
            )
        payload = json.loads(request.content)
        assert payload["truncate"] is False
        assert payload["dimensions"] == 768
        assert payload["input"] == ["one", "two"]
        return httpx.Response(
            200,
            json={
                "model": "embeddinggemma:latest",
                "embeddings": [[0.1] * 768, [0.2] * 768],
            },
        )

    client = OllamaEmbeddingClient(get_settings(), httpx.MockTransport(handler))
    model = client.resolve_model()
    result = client.embed(["one", "two"], model=model)
    client.close()

    assert canonical_model_name("embeddinggemma") == "embeddinggemma:latest"
    assert model.digest == digest
    assert len(result.embeddings) == 2
    first = configuration_fingerprint(get_settings(), model)
    changed = configuration_fingerprint(
        get_settings(), model.__class__(model.requested, model.canonical_name, "b" * 64)
    )
    assert first != changed
    assert len(requests) == 2


def test_wrong_embedding_dimension_fails() -> None:
    digest = "a" * 64

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"model": "embeddinggemma:latest", "digest": digest}]}
            )
        return httpx.Response(
            200,
            json={"model": "embeddinggemma:latest", "embeddings": [[0.1] * 767]},
        )

    client = OllamaEmbeddingClient(get_settings(), httpx.MockTransport(handler))
    model = client.resolve_model()
    with pytest.raises(EmbeddingDimensionMismatchError):
        client.embed(["text"], model=model)
    client.close()
