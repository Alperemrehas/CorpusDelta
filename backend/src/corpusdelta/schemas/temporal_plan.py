import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TemporalEdition(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_id: uuid.UUID
    year: int
    snapshot_fingerprint: str = Field(min_length=64, max_length=64)


class TemporalPair(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_document_id: uuid.UUID
    source_year: int
    target_document_id: uuid.UUID
    target_year: int
    source_snapshot_fingerprint: str = Field(min_length=64, max_length=64)
    target_snapshot_fingerprint: str = Field(min_length=64, max_length=64)
    comparison_config_fingerprint: str = Field(min_length=64, max_length=64)
    comparison_id: uuid.UUID | None
    comparison_state: Literal["READY", "MISSING", "STALE_OR_INCOMPATIBLE"]


class TemporalAnalysisPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    family_key: str
    editions: list[TemporalEdition]
    pairs: list[TemporalPair]
    temporal_plan_version: int = Field(ge=1)
    temporal_plan_fingerprint: str = Field(min_length=64, max_length=64)
