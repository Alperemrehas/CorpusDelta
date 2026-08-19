import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class ComparisonCreate(BaseModel):
    document_a_id: uuid.UUID
    document_b_id: uuid.UUID


class ComparisonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_document_id: uuid.UUID
    target_document_id: uuid.UUID
    comparison_type: Literal["TEMPORAL"]
    status: Literal["PENDING", "PROCESSING", "READY", "FAILED"]
    algorithm_version: int
    semantic_fallback_available: bool
    semantic_fallback_reason: str | None
    processing_phase: str | None
    summary: dict[str, Any]
    metrics: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ComparisonList(BaseModel):
    items: list[ComparisonResponse]
    total: int
    offset: int
    limit: int


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    side: Literal["SOURCE", "TARGET"]
    document_id: uuid.UUID
    section_id: uuid.UUID | None
    table_id: uuid.UUID | None
    chunk_id: uuid.UUID | None
    page_numbers: list[int]
    doc_item_refs: list[str]
    locator: dict[str, Any]
    snapshot: dict[str, Any]


class ComparisonItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_item_id: uuid.UUID | None
    item_key: str
    item_type: Literal["SECTION", "TABLE", "NUMERIC"]
    source_section_id: uuid.UUID | None
    target_section_id: uuid.UUID | None
    source_table_id: uuid.UUID | None
    target_table_id: uuid.UUID | None
    alignment_method: str
    alignment_score: float | None
    change_type: Literal["UNCHANGED", "MODIFIED", "ADDED", "REMOVED", "UNRESOLVED"]
    result: dict[str, Any]
    ordinal: int
    evidence: list[EvidenceResponse]


class ComparisonItemList(BaseModel):
    items: list[ComparisonItemResponse]
    total: int
    offset: int
    limit: int
