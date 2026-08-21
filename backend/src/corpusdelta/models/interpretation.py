import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from corpusdelta.db.base import Base


class InterpretationStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class InterpretationPhase(StrEnum):
    PACKET_ANALYSIS = "PACKET_ANALYSIS"
    SYNTHESIS = "SYNTHESIS"


class InterpretationPacketType(StrEnum):
    SECTION = "SECTION"
    TABLE_GROUP = "TABLE_GROUP"
    ADDED_REMOVED = "ADDED_REMOVED"
    UNRESOLVED = "UNRESOLVED"


class ComparisonInterpretation(Base):
    __tablename__ = "comparison_interpretations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','PROCESSING','READY','FAILED')",
            name="ck_comparison_interpretations_status",
        ),
        CheckConstraint(
            "processing_phase IS NULL OR processing_phase IN ('PACKET_ANALYSIS','SYNTHESIS')",
            name="ck_comparison_interpretations_phase",
        ),
        CheckConstraint(
            "NOT is_current OR status = 'READY'",
            name="ck_comparison_interpretations_current_ready",
        ),
        Index("ix_comparison_interpretations_status", "status"),
        Index("ix_comparison_interpretations_created_at", "created_at"),
        Index("ix_comparison_interpretations_model_digest", "canonical_model", "model_digest"),
        Index(
            "uq_comparison_interpretations_current",
            "comparison_id",
            unique=True,
            postgresql_where=text("is_current IS TRUE"),
        ),
        Index(
            "uq_comparison_interpretations_active_candidate",
            "comparison_id",
            unique=True,
            postgresql_where=text("is_current IS FALSE AND status IN ('PENDING','PROCESSING')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    comparison_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("comparisons.id", ondelete="CASCADE"), index=True
    )
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    supersedes_interpretation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("comparison_interpretations.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), default=InterpretationStatus.PENDING.value)
    processing_phase: Mapped[str | None] = mapped_column(String(32))
    deterministic_input_fingerprint: Mapped[str | None] = mapped_column(String(64))
    interpretation_config_fingerprint: Mapped[str | None] = mapped_column(String(64))
    requested_model: Mapped[str] = mapped_column(String(255))
    canonical_model: Mapped[str | None] = mapped_column(String(255))
    model_digest: Mapped[str | None] = mapped_column(String(64))
    prompt_contract_version: Mapped[int] = mapped_column(Integer)
    output_schema_version: Mapped[int] = mapped_column(Integer)
    packet_format_version: Mapped[int] = mapped_column(Integer)
    selection_version: Mapped[int] = mapped_column(Integer)
    temperature: Mapped[float] = mapped_column(Float)
    thinking_level: Mapped[str] = mapped_column(String(16))
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    celery_task_id: Mapped[str | None] = mapped_column(String(255))
    processing_attempt_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    synthesis: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    packets: Mapped[list["InterpretationPacket"]] = relationship(
        back_populates="interpretation", cascade="all, delete-orphan"
    )
    supersedes: Mapped["ComparisonInterpretation | None"] = relationship(
        remote_side="ComparisonInterpretation.id", foreign_keys=[supersedes_interpretation_id]
    )


class InterpretationPacket(Base):
    __tablename__ = "interpretation_packets"
    __table_args__ = (
        UniqueConstraint("interpretation_id", "packet_key", name="uq_interpretation_packets_key"),
        CheckConstraint(
            "packet_type IN ('SECTION','TABLE_GROUP','ADDED_REMOVED','UNRESOLVED')",
            name="ck_interpretation_packets_type",
        ),
        CheckConstraint(
            "status IN ('PENDING','PROCESSING','READY','FAILED')",
            name="ck_interpretation_packets_status",
        ),
        Index("ix_interpretation_packets_interpretation", "interpretation_id"),
        Index("ix_interpretation_packets_status", "interpretation_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    interpretation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("comparison_interpretations.id", ondelete="CASCADE")
    )
    packet_key: Mapped[str] = mapped_column(String(255))
    packet_type: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16), default=InterpretationStatus.PENDING.value)
    primary_comparison_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("comparison_items.id", ondelete="SET NULL")
    )
    included_comparison_item_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    allowed_evidence_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    packet_input_fingerprint: Mapped[str] = mapped_column(String(64))
    sequence: Mapped[int] = mapped_column(Integer)
    priority: Mapped[int] = mapped_column(Integer)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    interpretation: Mapped[ComparisonInterpretation] = relationship(back_populates="packets")
