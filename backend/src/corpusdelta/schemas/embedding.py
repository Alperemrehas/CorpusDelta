import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

EmbeddingStatusValue = Literal["PENDING", "PROCESSING", "READY", "FAILED"]


class EmbeddingStatusResponse(BaseModel):
    document_id: uuid.UUID
    status: EmbeddingStatusValue
    is_current: bool
    model: str | None
    model_digest: str | None
    current_model_digest: str
    dimension: int | None
    embedded_chunks: int
    total_chunks: int
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=20_000)
    top_k: int = Field(default=10, ge=1, le=100)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    family_key: str | None = None
    year: int | None = Field(default=None, ge=1000, le=9999)


class SearchResult(BaseModel):
    rank: int
    similarity: float
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    family_key: str
    year: int
    section_id: uuid.UUID | None
    section_title: str | None
    raw_text: str
    contextualized_text: str
    page_numbers: list[int]
    headings: list[str]
    captions: list[str]
    doc_item_refs: list[str]


class SearchResponse(BaseModel):
    query: str
    model: str
    model_digest: str
    results: list[SearchResult]
