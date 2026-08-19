import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

DocumentStatusValue = Literal["UPLOADED", "PROCESSING", "READY", "FAILED"]
EmbeddingStatusValue = Literal["PENDING", "PROCESSING", "READY", "FAILED"]


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    family_key: str
    year: int
    status: DocumentStatusValue
    embedding_status: EmbeddingStatusValue
    file_size_bytes: int
    page_count: int | None
    created_at: datetime
    updated_at: datetime


class DocumentList(BaseModel):
    items: list[DocumentSummary]
    total: int
    offset: int
    limit: int


class DocumentDetail(DocumentSummary):
    original_filename: str
    error_message: str | None
    processing_started_at: datetime | None
    processing_completed_at: datetime | None
    section_count: int
    table_count: int
    chunk_count: int


class DocumentStatusResponse(BaseModel):
    id: uuid.UUID
    status: DocumentStatusValue
    error_message: str | None
    updated_at: datetime


class EnqueueFailure(BaseModel):
    detail: str
    document_id: uuid.UUID
    status: Literal["UPLOADED"] = "UPLOADED"
