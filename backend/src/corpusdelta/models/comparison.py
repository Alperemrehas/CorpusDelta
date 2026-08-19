import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from corpusdelta.db.base import Base


class ComparisonStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class ComparisonType(StrEnum):
    TEMPORAL = "TEMPORAL"


class ComparisonItemType(StrEnum):
    SECTION = "SECTION"
    TABLE = "TABLE"
    NUMERIC = "NUMERIC"


class ChangeType(StrEnum):
    UNCHANGED = "UNCHANGED"
    MODIFIED = "MODIFIED"
    ADDED = "ADDED"
    REMOVED = "REMOVED"
    UNRESOLVED = "UNRESOLVED"


class Comparison(Base):
    __tablename__ = "comparisons"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','PROCESSING','READY','FAILED')",
            name="ck_comparisons_status",
        ),
        CheckConstraint("comparison_type = 'TEMPORAL'", name="ck_comparisons_type"),
        UniqueConstraint(
            "source_document_id",
            "target_document_id",
            "comparison_type",
            "comparison_config_fingerprint",
            "source_snapshot_fingerprint",
            "target_snapshot_fingerprint",
            name="uq_comparisons_identity",
        ),
        Index("ix_comparisons_status", "status"),
        Index("ix_comparisons_created_at", "created_at"),
        Index("ix_comparisons_source_document", "source_document_id"),
        Index("ix_comparisons_target_document", "target_document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    target_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    comparison_type: Mapped[str] = mapped_column(String(24), default=ComparisonType.TEMPORAL.value)
    status: Mapped[str] = mapped_column(String(16), default=ComparisonStatus.PENDING.value)
    algorithm_version: Mapped[int] = mapped_column(Integer)
    comparison_config_fingerprint: Mapped[str] = mapped_column(String(64))
    source_snapshot_fingerprint: Mapped[str] = mapped_column(String(64))
    target_snapshot_fingerprint: Mapped[str] = mapped_column(String(64))
    semantic_fallback_available: Mapped[bool] = mapped_column(default=False)
    semantic_fallback_reason: Mapped[str | None] = mapped_column(String(255))
    processing_phase: Mapped[str | None] = mapped_column(String(32))
    celery_task_id: Mapped[str | None] = mapped_column(String(255))
    processing_attempt_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    items: Mapped[list["ComparisonItem"]] = relationship(
        back_populates="comparison", cascade="all, delete-orphan"
    )


class ComparisonItem(Base):
    __tablename__ = "comparison_items"
    __table_args__ = (
        UniqueConstraint("comparison_id", "item_key", name="uq_comparison_items_key"),
        CheckConstraint(
            "item_type IN ('SECTION','TABLE','NUMERIC')", name="ck_comparison_items_type"
        ),
        CheckConstraint(
            "change_type IN ('UNCHANGED','MODIFIED','ADDED','REMOVED','UNRESOLVED')",
            name="ck_comparison_items_change_type",
        ),
        Index("ix_comparison_items_comparison", "comparison_id"),
        Index("ix_comparison_items_filters", "comparison_id", "item_type", "change_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    comparison_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("comparisons.id", ondelete="CASCADE")
    )
    parent_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("comparison_items.id", ondelete="CASCADE")
    )
    item_key: Mapped[str] = mapped_column(String(255))
    item_type: Mapped[str] = mapped_column(String(16))
    source_section_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_sections.id", ondelete="SET NULL")
    )
    target_section_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_sections.id", ondelete="SET NULL")
    )
    source_table_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_tables.id", ondelete="SET NULL")
    )
    target_table_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_tables.id", ondelete="SET NULL")
    )
    source_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="SET NULL")
    )
    target_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="SET NULL")
    )
    alignment_method: Mapped[str] = mapped_column(String(32))
    alignment_score: Mapped[float | None] = mapped_column(Float)
    change_type: Mapped[str] = mapped_column(String(16))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    ordinal: Mapped[int] = mapped_column(Integer)

    comparison: Mapped[Comparison] = relationship(back_populates="items")
    evidence: Mapped[list["ComparisonEvidence"]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )


class ComparisonEvidence(Base):
    __tablename__ = "comparison_evidence"
    __table_args__ = (
        CheckConstraint("side IN ('SOURCE','TARGET')", name="ck_comparison_evidence_side"),
        Index("ix_comparison_evidence_item", "comparison_item_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    comparison_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("comparison_items.id", ondelete="CASCADE")
    )
    side: Mapped[str] = mapped_column(String(8))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_sections.id", ondelete="SET NULL")
    )
    table_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_tables.id", ondelete="SET NULL")
    )
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="SET NULL")
    )
    page_numbers: Mapped[list[int]] = mapped_column(JSONB, default=list)
    doc_item_refs: Mapped[list[str]] = mapped_column(JSONB, default=list)
    locator: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)

    item: Mapped[ComparisonItem] = relationship(back_populates="evidence")
