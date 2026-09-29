import uuid
from enum import StrEnum

from pydantic import BaseModel, Field


class AskIntent(StrEnum):
    DOCUMENT_LOOKUP = "DOCUMENT_LOOKUP"
    STRUCTURED_TABLE_LOOKUP = "STRUCTURED_TABLE_LOOKUP"
    PAIRWISE_CHANGE = "PAIRWISE_CHANGE"
    MULTI_EDITION_EVOLUTION = "MULTI_EDITION_EVOLUTION"
    NUMERIC_SERIES = "NUMERIC_SERIES"
    TEMPORAL_PATTERN = "TEMPORAL_PATTERN"
    CHANGE_RANKING = "CHANGE_RANKING"
    AMBIGUOUS = "AMBIGUOUS"
    UNSUPPORTED = "UNSUPPORTED"


class AskAuthorityKind(StrEnum):
    DOCUMENT_EVIDENCE = "DOCUMENT_EVIDENCE"
    STRUCTURED_TABLE = "STRUCTURED_TABLE"
    PAIRWISE_COMPARISON = "PAIRWISE_COMPARISON"
    MULTI_EDITION_EVOLUTION = "MULTI_EDITION_EVOLUTION"
    NUMERIC_SERIES = "NUMERIC_SERIES"
    PATTERN_ANALYSIS = "PATTERN_ANALYSIS"
    CHANGE_RANKING = "CHANGE_RANKING"


class AskTemporalScopeKind(StrEnum):
    SINGLE_EDITION = "SINGLE_EDITION"
    LATEST_PAIR = "LATEST_PAIR"
    EXPLICIT_PAIR = "EXPLICIT_PAIR"
    MULTI_EDITION = "MULTI_EDITION"
    UNSPECIFIED = "UNSPECIFIED"


class AskPlanStatus(StrEnum):
    READY = "READY"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    UNSUPPORTED = "UNSUPPORTED"


class AskPlanReason(StrEnum):
    FAMILY_NOT_RESOLVED = "FAMILY_NOT_RESOLVED"
    EDITION_NOT_AVAILABLE = "EDITION_NOT_AVAILABLE"
    INSUFFICIENT_EDITIONS = "INSUFFICIENT_EDITIONS"
    AMBIGUOUS_TEMPORAL_SCOPE = "AMBIGUOUS_TEMPORAL_SCOPE"
    AMBIGUOUS_METRIC = "AMBIGUOUS_METRIC"
    AMBIGUOUS_ENTITY = "AMBIGUOUS_ENTITY"
    UNRESOLVED_REFERENCE = "UNRESOLVED_REFERENCE"
    UNSUPPORTED_TEMPORAL_SCOPE = "UNSUPPORTED_TEMPORAL_SCOPE"
    AUTHORITY_NOT_AVAILABLE = "AUTHORITY_NOT_AVAILABLE"
    NO_COMPARABLE_NUMERIC_SERIES = "NO_COMPARABLE_NUMERIC_SERIES"
    NO_MATCHING_STRUCTURED_ROWS = "NO_MATCHING_STRUCTURED_ROWS"
    UNSUPPORTED_INTENT = "UNSUPPORTED_INTENT"


INTENT_LABELS: dict[AskIntent, str] = {
    AskIntent.DOCUMENT_LOOKUP: "Document evidence lookup",
    AskIntent.STRUCTURED_TABLE_LOOKUP: "Structured table lookup",
    AskIntent.PAIRWISE_CHANGE: "Change between two editions",
    AskIntent.MULTI_EDITION_EVOLUTION: "Evolution across editions",
    AskIntent.NUMERIC_SERIES: "Numeric series across editions",
    AskIntent.TEMPORAL_PATTERN: "Temporal pattern across editions",
    AskIntent.CHANGE_RANKING: "Change ranking across editions",
    AskIntent.AMBIGUOUS: "Ambiguous request",
    AskIntent.UNSUPPORTED: "Unsupported request",
}
AUTHORITY_LABELS: dict[AskAuthorityKind, str] = {
    AskAuthorityKind.DOCUMENT_EVIDENCE: "Document evidence",
    AskAuthorityKind.STRUCTURED_TABLE: "Structured table rows",
    AskAuthorityKind.PAIRWISE_COMPARISON: "Deterministic edition comparison",
    AskAuthorityKind.MULTI_EDITION_EVOLUTION: "Deterministic structural lineage",
    AskAuthorityKind.NUMERIC_SERIES: "Deterministic numeric series",
    AskAuthorityKind.PATTERN_ANALYSIS: "Deterministic pattern analysis",
    AskAuthorityKind.CHANGE_RANKING: "Deterministic change ranking",
}
TEMPORAL_SCOPE_LABELS: dict[AskTemporalScopeKind, str] = {
    AskTemporalScopeKind.SINGLE_EDITION: "Single edition",
    AskTemporalScopeKind.LATEST_PAIR: "Latest two editions",
    AskTemporalScopeKind.EXPLICIT_PAIR: "Two named editions",
    AskTemporalScopeKind.MULTI_EDITION: "All available editions",
    AskTemporalScopeKind.UNSPECIFIED: "Selected scope",
}


class AskPlan(BaseModel):
    """Deterministic planning result: intent, scope, authority, constraints, eligibility."""

    intent: AskIntent
    intent_label: str
    authority: AskAuthorityKind
    authority_label: str
    temporal_scope: AskTemporalScopeKind
    temporal_scope_label: str
    family_key: str | None = None
    requested_editions: list[int] = Field(default_factory=list)
    resolved_editions: list[int] = Field(default_factory=list)
    document_ids: list[uuid.UUID] = Field(default_factory=list)
    entity_constraints: list[str] = Field(default_factory=list)
    metric_constraints: list[str] = Field(default_factory=list)
    pattern: str | None = None
    ranking_intent: str | None = None
    comparison_id: uuid.UUID | None = None
    status: AskPlanStatus
    reason: AskPlanReason | None = None
    execution_reason: AskPlanReason | None = None
    actionable_message: str | None = None
