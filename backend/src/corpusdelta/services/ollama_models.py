from dataclasses import dataclass
from typing import Any


class OllamaModelMetadataError(ValueError):
    """Base error for invalid or unavailable local Ollama model metadata."""


class OllamaModelNameError(OllamaModelMetadataError):
    pass


class OllamaModelUnavailableError(OllamaModelMetadataError):
    pass


class OllamaModelAmbiguousError(OllamaModelMetadataError):
    pass


class OllamaModelDigestError(OllamaModelMetadataError):
    pass


class OllamaModelListError(OllamaModelMetadataError):
    pass


@dataclass(frozen=True)
class ResolvedModel:
    requested: str
    canonical_name: str
    digest: str


def canonical_model_name(name: str) -> str:
    if not isinstance(name, str):
        raise OllamaModelNameError("Ollama model name must be a string")
    stripped = name.strip()
    if not stripped:
        raise OllamaModelNameError("Ollama model name cannot be empty")
    return stripped if ":" in stripped else f"{stripped}:latest"


def resolve_model_from_tags(payload: Any, *, requested: str) -> ResolvedModel:
    if not isinstance(payload, dict):
        raise OllamaModelListError("Ollama returned an invalid model list")
    models = payload.get("models")
    if not isinstance(models, list):
        raise OllamaModelListError("Ollama returned an invalid model list")

    canonical = canonical_model_name(requested)
    matches: list[dict[str, Any]] = []
    for item in models:
        if not isinstance(item, dict):
            continue
        name = item.get("model") or item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            item_canonical = canonical_model_name(name)
        except OllamaModelNameError:
            continue
        if item_canonical == canonical:
            matches.append(item)

    if not matches:
        raise OllamaModelUnavailableError(f"Configured Ollama model '{requested}' is not installed")
    if len(matches) > 1:
        raise OllamaModelAmbiguousError(
            f"Configured Ollama model '{requested}' resolved to multiple installed models"
        )

    digest = matches[0].get("digest")
    if not _is_valid_digest(digest):
        raise OllamaModelDigestError("Ollama model digest is missing or invalid")
    assert isinstance(digest, str)

    return ResolvedModel(
        requested=requested,
        canonical_name=canonical,
        digest=digest,
    )


def _is_valid_digest(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdefABCDEF" for character in value)
    )
