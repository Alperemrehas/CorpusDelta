import pytest

from corpusdelta.services.ollama_models import (
    OllamaModelAmbiguousError,
    OllamaModelDigestError,
    OllamaModelUnavailableError,
    canonical_model_name,
    resolve_model_from_tags,
)


def test_canonical_model_name_and_tag_resolution() -> None:
    digest = "a" * 64
    model = resolve_model_from_tags(
        {"models": [{"name": "gpt-oss:20b", "digest": digest}]},
        requested="gpt-oss:20b",
    )

    assert canonical_model_name("embeddinggemma") == "embeddinggemma:latest"
    assert model.canonical_name == "gpt-oss:20b"
    assert model.digest == digest


def test_model_resolution_rejects_missing_ambiguous_and_invalid_digest() -> None:
    with pytest.raises(OllamaModelUnavailableError):
        resolve_model_from_tags({"models": []}, requested="gpt-oss:20b")

    with pytest.raises(OllamaModelAmbiguousError):
        resolve_model_from_tags(
            {
                "models": [
                    {"name": "gpt-oss:20b", "digest": "a" * 64},
                    {"model": "gpt-oss:20b", "digest": "b" * 64},
                ]
            },
            requested="gpt-oss:20b",
        )

    with pytest.raises(OllamaModelDigestError):
        resolve_model_from_tags(
            {"models": [{"name": "gpt-oss:20b", "digest": "not-a-digest"}]},
            requested="gpt-oss:20b",
        )
