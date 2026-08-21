import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StructuralLineageKind(StrEnum):
    SECTION = "SECTION"
    TABLE = "TABLE"


class EvolutionEventType(StrEnum):
    CONTINUED = "CONTINUED"
    MODIFIED_ACROSS_EDITIONS = "MODIFIED_ACROSS_EDITIONS"
    ADDED = "ADDED"
    REMOVED = "REMOVED"
    LINEAGE_BREAK = "LINEAGE_BREAK"


class NumericTrend(StrEnum):
    INCREASING = "INCREASING"
    DECREASING = "DECREASING"
    REVERSAL = "REVERSAL"
    INDETERMINATE = "INDETERMINATE"


class NumericPointKind(StrEnum):
    NUMBER = "NUMBER"
    PERCENT = "PERCENT"


class TemporalAuthorityReference(BaseModel):
    model_config = ConfigDict(frozen=True)

    comparison_id: uuid.UUID
    comparison_item_id: uuid.UUID
    evidence_ids: tuple[uuid.UUID, ...] = ()


class StructuralTemporalPoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_id: uuid.UUID
    year: int
    entity_id: uuid.UUID
    kind: StructuralLineageKind
    m4_change_type: str
    authority: TemporalAuthorityReference


class TemporalEvolutionEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_type: EvolutionEventType
    year: int
    authority: TemporalAuthorityReference | None = None


class StructuralTemporalLineage(BaseModel):
    model_config = ConfigDict(frozen=True)

    lineage_id: str
    kind: StructuralLineageKind
    points: tuple[StructuralTemporalPoint, ...]
    events: tuple[TemporalEvolutionEvent, ...]


class NumericTemporalPoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_id: uuid.UUID
    year: int
    table_id: uuid.UUID
    value: str
    raw_value: Any = None
    kind: NumericPointKind
    authority: TemporalAuthorityReference


class NumericTemporalSeries(BaseModel):
    model_config = ConfigDict(frozen=True)

    series_id: str
    normalized_row_key: str
    normalized_column: str
    points: tuple[NumericTemporalPoint, ...]
    trend: NumericTrend
    authority: tuple[TemporalAuthorityReference, ...]


class TemporalLineageBreak(BaseModel):
    model_config = ConfigDict(frozen=True)

    break_type: str
    source_document_id: uuid.UUID
    source_year: int
    target_document_id: uuid.UUID
    target_year: int
    reason: str
    authority: TemporalAuthorityReference | None = None


class TemporalLineageResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    family_key: str
    temporal_plan_fingerprint: str = Field(min_length=64, max_length=64)
    temporal_lineage_version: int = Field(ge=1)
    temporal_lineage_fingerprint: str = Field(min_length=64, max_length=64)
    structural_lineages: tuple[StructuralTemporalLineage, ...]
    numeric_series: tuple[NumericTemporalSeries, ...]
    breaks: tuple[TemporalLineageBreak, ...]
