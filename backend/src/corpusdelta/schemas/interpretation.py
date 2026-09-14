import uuid
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    relative_percentage_change_display: str | None = None
    percentage_point_delta: str | None
    percentage_point_delta_display: str | None = None
    numeric_presentation_policy_version: int = Field(default=1, ge=1)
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


class Level2SynthesisCoverage(BaseModel):
    """Authoritative coverage of the validated Level 1 inputs used by Level 2."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    packets_available: int = Field(ge=1)
    packets_included: int = Field(ge=1)
    packets_omitted: int = Field(ge=0)
    included_packet_keys: list[str] = Field(min_length=1)
    omitted_packet_keys: list[str] = Field(default_factory=list)
    upstream_omitted_packet_count: int = Field(ge=0)
    upstream_omitted_item_count: int = Field(ge=0)
    # Observation-level coverage is deterministic and only present for schema-v2 grounded
    # synthesis. Legacy schema-v1 records predate the observation catalog and leave it null.
    observations_available: int | None = Field(default=None, ge=0)
    observations_offered: int | None = Field(default=None, ge=0)
    observations_omitted: int | None = Field(default=None, ge=0)
    synthesis_scope: Literal["COMPLETE", "BOUNDED"] | None = None

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        if self.packets_included != len(self.included_packet_keys):
            raise ValueError("packets_included must match included_packet_keys")
        if self.packets_omitted != len(self.omitted_packet_keys):
            raise ValueError("packets_omitted must match omitted_packet_keys")
        if self.packets_available != self.packets_included + self.packets_omitted:
            raise ValueError("packets_available must equal included plus omitted packets")
        all_keys = [*self.included_packet_keys, *self.omitted_packet_keys]
        if len(all_keys) != len(set(all_keys)):
            raise ValueError("synthesis coverage packet keys must be unique")

        observation_fields = (
            self.observations_available,
            self.observations_offered,
            self.observations_omitted,
            self.synthesis_scope,
        )
        if any(value is None for value in observation_fields):
            if any(value is not None for value in observation_fields):
                raise ValueError("observation coverage fields must be supplied together")
            return self
        assert self.observations_available is not None
        assert self.observations_offered is not None
        assert self.observations_omitted is not None
        if self.observations_available != self.observations_offered + self.observations_omitted:
            raise ValueError("observations_available must equal offered plus omitted observations")
        bounded = self.packets_omitted > 0 or self.observations_omitted > 0
        expected_scope = "BOUNDED" if bounded else "COMPLETE"
        if self.synthesis_scope != expected_scope:
            raise ValueError(f"synthesis_scope must be {expected_scope} for this coverage")
        return self


class Level2PacketSummary(BaseModel):
    """Validated Level 1 output exposed to the comparison-level synthesizer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    packet_key: str = Field(min_length=1, max_length=512)
    sequence: int = Field(ge=1)
    priority: int = Field(ge=0)
    headline: str = Field(min_length=1, max_length=300)
    assessment: Literal["IMPROVEMENT", "REGRESSION", "MIXED", "NEUTRAL", "UNCERTAIN"]
    materiality: Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"]
    claims: list[InterpretationClaim] = Field(default_factory=list)
    contradictions: list[InterpretationContradiction] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class Level2ObservationCatalogEntry(BaseModel):
    """Compact model-facing identity for one substantive validated Level 1 observation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    observation_id: str = Field(pattern=r"^l1obs:[0-9a-f]{64}$")
    packet_key: str = Field(min_length=1, max_length=512)
    kind: Literal["CLAIM", "CONTRADICTION"]
    statement: str = Field(min_length=1, max_length=1200)
    contradiction_classification: (
        Literal[
            "APPARENT_TENSION",
            "APPARENT_CONTRADICTION",
            "INSUFFICIENT_EVIDENCE",
        ]
        | None
    ) = None


class Level2SynthesisInput(BaseModel):
    """Bounded comparison-level input built only from validated Level 1 outputs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(ge=1)
    source_year: int = Field(ge=1)
    target_year: int = Field(ge=1)
    deterministic_summary: dict[str, Any]
    packet_build_coverage: PacketBuildCoverage
    packets: list[Level2PacketSummary] = Field(min_length=1)
    observation_catalog: list[Level2ObservationCatalogEntry] = Field(default_factory=list)
    coverage: Level2SynthesisCoverage


class Level2GroundedTheme(BaseModel):
    """Qualitative Level 2 grouping grounded in validated Level 1 observations.

    The title is a presentation/grouping label, never independent factual authority.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    observation_ids: list[str] = Field(default_factory=list)


class Level2GroupedThemes(BaseModel):
    """The complete model-facing schema-v2 Level 2 contract: grouping only.

    Everything else in the persisted synthesis (coverage, claims, contradictions,
    schema version) is deterministic envelope data that the model never emits.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    major_themes: list[Level2GroundedTheme] = Field(default_factory=list)


class Level2ComparisonSynthesis(BaseModel):
    """Persisted/API contract for one temporal comparison synthesis.

    Schema v1 (legacy, read-only) carries model-authored headline, assessment, string
    themes, claims, and contradictions. Schema v2 carries grounded theme objects from the
    model plus a deterministic envelope; headline and overall_assessment are null because
    they are not AI authority in the grounded contract.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(ge=1)
    headline: str | None = Field(default=None, min_length=1, max_length=300)
    overall_assessment: (
        Literal["IMPROVEMENT", "REGRESSION", "MIXED", "NEUTRAL", "UNCERTAIN"] | None
    ) = None
    major_themes: list[str | Level2GroundedTheme] = Field(default_factory=list)
    claims: list[InterpretationClaim] = Field(default_factory=list)
    contradictions: list[InterpretationContradiction] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    coverage: Level2SynthesisCoverage
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_legacy_shape(self) -> Self:
        if self.schema_version < 2 and (self.headline is None or self.overall_assessment is None):
            raise ValueError("schema-v1 synthesis requires headline and overall_assessment")
        return self
