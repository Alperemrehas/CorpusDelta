import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from corpusdelta.db.base import Base


class DocumentStatus(StrEnum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class EmbeddingStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('UPLOADED', 'PROCESSING', 'READY', 'FAILED')",
            name="ck_documents_status",
        ),
        CheckConstraint("file_size_bytes > 0", name="ck_documents_file_size_positive"),
        CheckConstraint("year BETWEEN 1000 AND 9999", name="ck_documents_year_four_digits"),
        CheckConstraint(
            "embedding_status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED')",
            name="ck_documents_embedding_status",
        ),
        Index("ix_documents_status", "status"),
        Index("ix_documents_family_year", "family_key", "year"),
        Index("ix_documents_created_at", "created_at"),
        Index("ix_documents_sha256", "sha256"),
        Index("ix_documents_embedding_status", "embedding_status"),
        Index(
            "uq_documents_active_content",
            "sha256",
            "family_key",
            "year",
            unique=True,
            postgresql_where=text("status <> 'FAILED'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(500))
    family_key: Mapped[str] = mapped_column(String(100))
    year: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(16), default=DocumentStatus.UPLOADED.value)
    original_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    file_size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    source_path: Mapped[str] = mapped_column(Text)
    docling_path: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    extracted_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    celery_task_id: Mapped[str | None] = mapped_column(String(255))
    processing_attempt_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    embedding_status: Mapped[str] = mapped_column(String(16), default=EmbeddingStatus.PENDING.value)
    embedding_model: Mapped[str | None] = mapped_column(String(255))
    embedding_model_digest: Mapped[str | None] = mapped_column(String(64))
    embedding_dimension: Mapped[int | None] = mapped_column(SmallInteger)
    embedding_config_fingerprint: Mapped[str | None] = mapped_column(String(64))
    embedding_task_id: Mapped[str | None] = mapped_column(String(255))
    embedding_attempt_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    embedding_error_message: Mapped[str | None] = mapped_column(Text)
    embedding_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    embedding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    sections: Mapped[list["DocumentSection"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    tables: Mapped[list["DocumentTable"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentSection(Base):
    __tablename__ = "document_sections"
    __table_args__ = (UniqueConstraint("document_id", "ordinal"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    parent_section_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_sections.id", ondelete="SET NULL"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    docling_ref: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    level: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    provenance: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)

    document: Mapped[Document] = relationship(back_populates="sections")
    parent: Mapped["DocumentSection | None"] = relationship(remote_side="DocumentSection.id")


class DocumentTable(Base):
    __tablename__ = "document_tables"
    __table_args__ = (UniqueConstraint("document_id", "ordinal"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_sections.id", ondelete="SET NULL"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    docling_ref: Mapped[str | None] = mapped_column(Text)
    caption: Mapped[str | None] = mapped_column(Text)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    headers: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    structured_data: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    markdown: Mapped[str] = mapped_column(Text)
    provenance: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)

    document: Mapped[Document] = relationship(back_populates="tables")
    section: Mapped[DocumentSection | None] = relationship()


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "ordinal"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_sections.id", ondelete="SET NULL"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    raw_text: Mapped[str] = mapped_column(Text)
    contextualized_text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    headings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    captions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    page_numbers: Mapped[list[int]] = mapped_column(JSONB, default=list)
    doc_item_refs: Mapped[list[str]] = mapped_column(JSONB, default=list)

    document: Mapped[Document] = relationship(back_populates="chunks")
    section: Mapped[DocumentSection | None] = relationship()
    embedding: Mapped["ChunkEmbedding | None"] = relationship(
        back_populates="chunk", cascade="all, delete-orphan", uselist=False
    )


class ChunkEmbedding(Base):
    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        CheckConstraint("dimension = 768", name="ck_chunk_embeddings_dimension"),
        Index("ix_chunk_embeddings_model_digest", "model", "model_digest"),
    )

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True
    )
    embedding: Mapped[list[float]] = mapped_column(VECTOR(768))
    model: Mapped[str] = mapped_column(String(255))
    model_digest: Mapped[str] = mapped_column(String(64))
    dimension: Mapped[int] = mapped_column(SmallInteger)
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    embedding_config_fingerprint: Mapped[str] = mapped_column(String(64))
    embedded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())

    chunk: Mapped[DocumentChunk] = relationship(back_populates="embedding")
