import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from corpusdelta.schemas.interpretation import (
    Level1PacketInterpretation,
    Level2ComparisonSynthesis,
)

InterpretationCurrentness = Literal["CURRENT", "STALE", "UNKNOWN"]
InterpretationLifecycleStatus = Literal["PENDING", "PROCESSING", "READY", "FAILED"]
InterpretationProcessingPhase = Literal["PACKET_ANALYSIS", "SYNTHESIS"]
InterpretationPacketType = Literal["SECTION", "TABLE_GROUP", "ADDED_REMOVED", "UNRESOLVED"]


class InterpretationPacketProgress(BaseModel):
    total: int
    pending: int
    processing: int
    ready: int
    failed: int


class InterpretationProvenanceResponse(BaseModel):
    requested_model: str
    canonical_model: str | None
    model_digest: str | None
    deterministic_input_fingerprint: str | None
    interpretation_config_fingerprint: str | None
    prompt_contract_version: int
    output_schema_version: int
    packet_format_version: int
    selection_version: int
    temperature: float
    thinking_level: str


class InterpretationGenerationStatusResponse(BaseModel):
    id: uuid.UUID
    status: InterpretationLifecycleStatus
    processing_phase: InterpretationProcessingPhase | None
    is_current: bool
    supersedes_interpretation_id: uuid.UUID | None
    celery_task_id: str | None
    packet_progress: InterpretationPacketProgress
    provenance: InterpretationProvenanceResponse
    metrics: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class InterpretationStatusResponse(BaseModel):
    comparison_id: uuid.UUID
    comparison_status: InterpretationLifecycleStatus
    currentness: InterpretationCurrentness | None
    current: InterpretationGenerationStatusResponse | None
    candidate: InterpretationGenerationStatusResponse | None


class InterpretationTriggerResponse(BaseModel):
    interpretation_id: uuid.UUID
    status: InterpretationLifecycleStatus
    created: bool
    enqueued: bool
    reused_current: bool


class InterpretationEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    comparison_item_id: uuid.UUID
    side: Literal["SOURCE", "TARGET"]
    document_id: uuid.UUID
    section_id: uuid.UUID | None
    table_id: uuid.UUID | None
    chunk_id: uuid.UUID | None
    page_numbers: list[int]
    doc_item_refs: list[str]
    locator: dict[str, Any]
    snapshot: dict[str, Any]


class InterpretationPacketResponse(BaseModel):
    id: uuid.UUID
    packet_key: str
    packet_type: InterpretationPacketType
    sequence: int
    priority: int
    primary_comparison_item_id: uuid.UUID | None
    included_comparison_item_ids: list[uuid.UUID]
    result: Level1PacketInterpretation
    evidence: list[InterpretationEvidenceResponse]
    metrics: dict[str, Any]
    completed_at: datetime | None


class InterpretationPacketList(BaseModel):
    items: list[InterpretationPacketResponse]
    total: int
    offset: int
    limit: int


class InterpretationGroundedObservationResponse(BaseModel):
    observation_id: str
    packet_key: str
    kind: Literal["CLAIM", "CONTRADICTION"]
    statement: str
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    caveat: str | None
    contradiction_classification: (
        Literal[
            "APPARENT_TENSION",
            "APPARENT_CONTRADICTION",
            "INSUFFICIENT_EVIDENCE",
        ]
        | None
    )
    evidence_reference_count: int
    numeric_reference_count: int


class InterpretationResultResponse(BaseModel):
    comparison_id: uuid.UUID
    interpretation_id: uuid.UUID
    currentness: InterpretationCurrentness
    synthesis: Level2ComparisonSynthesis
    grounded_observations: list[InterpretationGroundedObservationResponse] = Field(
        default_factory=list
    )
    provenance: InterpretationProvenanceResponse
    metrics: dict[str, Any]
    packet_count: int
    completed_at: datetime
