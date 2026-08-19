import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PacketEvidence(BaseModel):
    model_config = ConfigDict(frozen=True)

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


class PacketFinding(BaseModel):
    model_config = ConfigDict(frozen=True)

    comparison_item_id: uuid.UUID
    parent_comparison_item_id: uuid.UUID | None
    item_key: str
    item_type: Literal["SECTION", "TABLE", "NUMERIC"]
    change_type: Literal["UNCHANGED", "MODIFIED", "ADDED", "REMOVED", "UNRESOLVED"]
    alignment_method: str
    alignment_score: float | None
    ordinal: int
    result: dict[str, Any]
    evidence_ids: list[uuid.UUID]


class NumericFact(BaseModel):
    """Authoritative numeric fact copied from a Milestone 4 comparison item."""

    model_config = ConfigDict(frozen=True)

    numeric_fact_id: str
    comparison_item_id: uuid.UUID
    parent_table_item_id: uuid.UUID
    row_key: str
    column: str
    source_raw: Any
    target_raw: Any
    source_value: str
    target_value: str
    absolute_delta: str
    relative_percentage_change: str | None
    percentage_point_delta: str | None
    reason: str | None = None
    evidence_ids: list[uuid.UUID]


class PacketLocalCoverage(BaseModel):
    model_config = ConfigDict(frozen=True)

    numeric_total: int = 0
    numeric_included: int = 0
    numeric_omitted: int = 0
    evidence_count: int = 0
    character_count: int = 0
    truncated: bool = False


class AnalysisPacket(BaseModel):
    model_config = ConfigDict(frozen=True)

    packet_key: str
    packet_type: Literal["SECTION", "TABLE_GROUP", "ADDED_REMOVED", "UNRESOLVED"]
    primary_comparison_item_id: uuid.UUID
    sequence: int
    priority: int
    selection_reason: str
    findings: list[PacketFinding]
    evidence: list[PacketEvidence]
    numeric_facts: list[NumericFact]
    included_comparison_item_ids: list[uuid.UUID]
    allowed_evidence_ids: list[uuid.UUID]
    numeric_fact_ids: list[str]
    coverage: PacketLocalCoverage
    packet_input_fingerprint: str = Field(min_length=64, max_length=64)


class PacketBuildCoverage(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_items: int
    eligible_items: int
    selected_items: int
    skipped_unchanged_items: int
    skipped_page_only_sections: int
    omitted_packet_count: int
    omitted_item_ids: list[uuid.UUID]


class PacketBuildResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    packets: list[AnalysisPacket]
    coverage: PacketBuildCoverage


class InterpretationClaim(BaseModel):
    """One evidence-bound qualitative statement returned by the analysis model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    statement: str = Field(min_length=1, max_length=1200)
    comparison_item_ids: list[uuid.UUID] = Field(min_length=1)
    evidence_ids: list[uuid.UUID] = Field(min_length=1)
    numeric_fact_ids: list[str] = Field(default_factory=list)
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    caveat: str | None = Field(default=None, max_length=600)


class InterpretationContradiction(BaseModel):
    """An apparent tension/contradiction observation, never a ground-truth assertion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    classification: Literal[
        "NONE",
        "APPARENT_TENSION",
        "APPARENT_CONTRADICTION",
        "INSUFFICIENT_EVIDENCE",
    ]
    statement: str = Field(min_length=1, max_length=1200)
    comparison_item_ids: list[uuid.UUID] = Field(min_length=1)
    evidence_ids: list[uuid.UUID] = Field(min_length=1)
    numeric_fact_ids: list[str] = Field(default_factory=list)
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    caveat: str | None = Field(default=None, max_length=600)


class Level1PacketInterpretation(BaseModel):
    """Strict structured-output contract for one bounded Level 1 packet."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(ge=1)
    packet_key: str = Field(min_length=1, max_length=512)
    headline: str = Field(min_length=1, max_length=300)
    assessment: Literal["IMPROVEMENT", "REGRESSION", "MIXED", "NEUTRAL", "UNCERTAIN"]
    materiality: Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"]
    claims: list[InterpretationClaim] = Field(default_factory=list)
    contradictions: list[InterpretationContradiction] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
