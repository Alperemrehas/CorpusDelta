import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from corpusdelta.schemas.ask_answer import AskAnswerBrief
from corpusdelta.schemas.ask_plan import AskPlan


class AskScopeMode(StrEnum):
    FAMILY = "FAMILY"
    DOCUMENTS = "DOCUMENTS"
    ALL_DOCUMENTS = "ALL_DOCUMENTS"


class AskAnswerType(StrEnum):
    DOCUMENT_EVIDENCE = "DOCUMENT_EVIDENCE"
    PAIRWISE_CHANGE = "PAIRWISE_CHANGE"
    TEMPORAL_EVOLUTION = "TEMPORAL_EVOLUTION"
    NUMERIC_TEMPORAL = "NUMERIC_TEMPORAL"


class AskStatus(StrEnum):
    ANSWERED = "ANSWERED"
    EVIDENCE_ONLY = "EVIDENCE_ONLY"
    INSUFFICIENT_AUTHORITY = "INSUFFICIENT_AUTHORITY"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    UNSUPPORTED_REQUEST = "UNSUPPORTED_REQUEST"


class AskValidationState(StrEnum):
    VALIDATED = "VALIDATED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    VALIDATION_FAILED = "VALIDATION_FAILED"


class AskAnalysisKind(StrEnum):
    NUMERIC_TABLE_COMPARISON = "NUMERIC_TABLE_COMPARISON"
    MULTI_EDITION_NUMERIC_ANALYSIS = "MULTI_EDITION_NUMERIC_ANALYSIS"
    MULTI_EDITION_PATTERN_ANALYSIS = "MULTI_EDITION_PATTERN_ANALYSIS"
    MULTI_EDITION_CHANGE_RANKING = "MULTI_EDITION_CHANGE_RANKING"


class AskTemporalPattern(StrEnum):
    CONSISTENTLY_INCREASING = "CONSISTENTLY_INCREASING"
    CONSISTENTLY_DECREASING = "CONSISTENTLY_DECREASING"
    REVERSAL = "REVERSAL"


class AskTemporalRankingIntent(StrEnum):
    LARGEST_INCREASE = "LARGEST_INCREASE"
    LARGEST_DECREASE = "LARGEST_DECREASE"
    LARGEST_ABSOLUTE_CHANGE = "LARGEST_ABSOLUTE_CHANGE"


class AskMetricCellState(StrEnum):
    AUTHORITATIVE_CHANGE = "AUTHORITATIVE_CHANGE"
    NO_M4_NUMERIC_ITEM = "NO_M4_NUMERIC_ITEM"
    BLANK_SOURCE = "BLANK_SOURCE"
    BLANK_TARGET = "BLANK_TARGET"
    MISSING_ROW = "MISSING_ROW"
    METRIC_NOT_AVAILABLE = "METRIC_NOT_AVAILABLE"


class AskPredicateOperator(StrEnum):
    INCREASED = "INCREASED"
    DECREASED = "DECREASED"


class AskAnalyticalPredicate(BaseModel):
    metric: str
    operator: AskPredicateOperator


class AskAnalyticalPredicateGroup(BaseModel):
    alternatives: list[AskAnalyticalPredicate] = Field(min_length=1)


class AskScope(BaseModel):
    mode: AskScopeMode = AskScopeMode.FAMILY
    family_key: str | None = None
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    years: list[int] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_mode(self) -> "AskScope":
        self.years = sorted(set(self.years))
        if any(year < 1000 or year > 9999 for year in self.years):
            raise ValueError("scope years must be four-digit years")
        if self.mode == AskScopeMode.FAMILY and not (self.family_key or "").strip():
            raise ValueError("family_key is required for FAMILY scope")
        if self.mode == AskScopeMode.DOCUMENTS and not self.document_ids:
            raise ValueError("document_ids are required for DOCUMENTS scope")
        return self


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=20_000)
    scope: AskScope


class AskResolvedScope(BaseModel):
    mode: AskScopeMode
    family_key: str | None
    document_ids: list[uuid.UUID]
    years: list[int]


class AskCitation(BaseModel):
    citation_id: str
    authority_type: str
    document_id: uuid.UUID | None = None
    document_title: str | None = None
    year: int | None = None
    page_numbers: list[int] = Field(default_factory=list)
    excerpt: str
    section_title: str | None = None
    table_id: uuid.UUID | None = None
    comparison_id: uuid.UUID | None = None
    comparison_item_id: uuid.UUID | None = None
    evidence_id: uuid.UUID | None = None
    lineage_id: str | None = None
    numeric_series_id: str | None = None
    structured_data: dict[str, Any] | None = None


class AskDeterministicFact(BaseModel):
    fact_id: str
    fact_type: str
    statement: str
    value: str | None = None
    unit: str | None = None
    citation_ids: list[str] = Field(default_factory=list)


class AskModelOutput(BaseModel):
    answer: str = Field(min_length=1, max_length=12_000)
    citation_ids: list[str] = Field(min_length=1, max_length=30)
    limitations: list[str] = Field(default_factory=list, max_length=10)


class AskValidation(BaseModel):
    state: AskValidationState
    technical_issues: list[str] = Field(default_factory=list)


class AskAnalysisEvidenceReference(BaseModel):
    evidence_id: uuid.UUID
    side: str
    document_id: uuid.UUID
    page_numbers: list[int] = Field(default_factory=list)


class AskMetricCell(BaseModel):
    fact_id: str
    state: AskMetricCellState
    normalized_row_key: str
    metric: str
    source_raw: Any = None
    target_raw: Any = None
    source_value: str | None = None
    target_value: str | None = None
    absolute_delta: str | None = None
    absolute_delta_display: str | None = None
    relative_percentage_change: str | None = None
    relative_percentage_change_display: str | None = None
    percentage_point_delta: str | None = None
    percentage_point_delta_display: str | None = None
    numeric_kind: str | None = None
    comparison_item_id: uuid.UUID | None = None
    evidence: list[AskAnalysisEvidenceReference] = Field(default_factory=list)


class AskAnalyticalRow(BaseModel):
    normalized_key: str
    display_label: str
    metrics: list[AskMetricCell]


class AskKeyChange(BaseModel):
    fact_id: str
    metric: str
    normalized_row_key: str
    display_label: str
    source_value: str
    target_value: str
    absolute_delta: str
    absolute_delta_display: str
    relative_percentage_change_display: str | None = None
    percentage_point_delta_display: str | None = None
    direction: AskPredicateOperator
    comparison_item_id: uuid.UUID


class AskAnalysisCoverage(BaseModel):
    total_rows: int
    matched_rows: int
    returned_rows: int
    omitted_rows: int
    truncated: bool
    authoritative_cells: int
    unavailable_cells: int
    increase_counts: dict[str, int] = Field(default_factory=dict)
    decrease_counts: dict[str, int] = Field(default_factory=dict)


class AskTableProjection(BaseModel):
    table_item_id: uuid.UUID
    source_table_id: uuid.UUID
    target_table_id: uuid.UUID
    dimension_labels: list[str]
    requested_metrics: list[str]
    available_metrics: list[str]
    unavailable_metrics: list[str]
    predicate_groups: list[AskAnalyticalPredicateGroup] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    deterministic_summary: str
    coverage: AskAnalysisCoverage
    rows: list[AskAnalyticalRow]
    key_changes: list[AskKeyChange]


class AskNumericTableAnalysis(BaseModel):
    kind: AskAnalysisKind = AskAnalysisKind.NUMERIC_TABLE_COMPARISON
    comparison_id: uuid.UUID
    source_document_id: uuid.UUID
    target_document_id: uuid.UUID
    source_year: int
    target_year: int
    selected_table_item_id: uuid.UUID
    deterministic_summary: str
    tables: list[AskTableProjection]


class AskTemporalNumericPoint(BaseModel):
    document_id: uuid.UUID
    year: int
    table_id: uuid.UUID
    value: str
    raw_value: Any = None
    numeric_kind: str
    comparison_id: uuid.UUID
    comparison_item_id: uuid.UUID
    evidence: list[AskAnalysisEvidenceReference] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)


class AskTemporalNumericSegment(BaseModel):
    series_id: str
    normalized_row_key: str
    normalized_column: str
    first_year: int
    last_year: int
    trend: str
    numeric_kind: str
    points: list[AskTemporalNumericPoint]


class AskTemporalBoundary(BaseModel):
    break_type: str
    source_year: int
    target_year: int
    reason: str
    comparison_id: uuid.UUID | None = None
    comparison_item_id: uuid.UUID | None = None
    evidence_ids: list[uuid.UUID] = Field(default_factory=list)


class AskTemporalCoverage(BaseModel):
    editions_in_scope: list[int]
    editions_represented: list[int]
    missing_editions: list[int]
    segment_count: int
    continuity_complete: bool


class AskMultiEditionNumericAnalysis(BaseModel):
    kind: AskAnalysisKind = AskAnalysisKind.MULTI_EDITION_NUMERIC_ANALYSIS
    family_key: str
    entity_label: str
    metric_label: str
    temporal_plan_version: int
    temporal_plan_fingerprint: str
    temporal_lineage_version: int
    temporal_lineage_fingerprint: str
    deterministic_summary: str
    citation_ids: list[str] = Field(default_factory=list)
    coverage: AskTemporalCoverage
    segments: list[AskTemporalNumericSegment]
    boundaries: list[AskTemporalBoundary] = Field(default_factory=list)


class AskTemporalPatternMatch(BaseModel):
    entity_label: str
    metric_label: str
    trend: str
    coverage: AskTemporalCoverage
    segment: AskTemporalNumericSegment
    citation_ids: list[str] = Field(default_factory=list)


class AskTemporalPatternCoverage(BaseModel):
    editions_in_scope: list[int]
    total_series: int
    grouped_identities: int
    eligible_continuous_identities: int
    matched_identities: int
    returned_identities: int
    omitted_identities: int
    truncated: bool
    excluded_discontinuous_or_incomplete: int


class AskMultiEditionPatternAnalysis(BaseModel):
    kind: AskAnalysisKind = AskAnalysisKind.MULTI_EDITION_PATTERN_ANALYSIS
    family_key: str
    requested_pattern: AskTemporalPattern
    metric_label: str | None = None
    temporal_plan_version: int
    temporal_plan_fingerprint: str
    temporal_lineage_version: int
    temporal_lineage_fingerprint: str
    deterministic_summary: str
    citation_ids: list[str] = Field(default_factory=list)
    coverage: AskTemporalPatternCoverage
    matches: list[AskTemporalPatternMatch]
    limitations: list[str] = Field(default_factory=list)


class AskTemporalRankingMatch(BaseModel):
    rank: int
    entity_label: str
    metric_label: str
    first_year: int
    latest_year: int
    first_value: str
    latest_value: str
    signed_delta: str
    signed_delta_display: str
    absolute_delta: str
    absolute_delta_display: str
    numeric_kind: str
    trend: str
    coverage: AskTemporalCoverage
    segment: AskTemporalNumericSegment
    citation_ids: list[str] = Field(default_factory=list)


class AskTemporalRankingCoverage(BaseModel):
    editions_in_scope: list[int]
    total_series: int
    grouped_identities: int
    eligible_continuous_identities: int
    ranked_identities: int
    returned_identities: int
    omitted_identities: int
    truncated: bool
    excluded_discontinuous_or_incomplete: int
    excluded_invalid_numeric: int


class AskMultiEditionChangeRankingAnalysis(BaseModel):
    kind: AskAnalysisKind = AskAnalysisKind.MULTI_EDITION_CHANGE_RANKING
    family_key: str
    ranking_intent: AskTemporalRankingIntent
    metric_label: str
    temporal_plan_version: int
    temporal_plan_fingerprint: str
    temporal_lineage_version: int
    temporal_lineage_fingerprint: str
    deterministic_summary: str
    citation_ids: list[str] = Field(default_factory=list)
    coverage: AskTemporalRankingCoverage
    matches: list[AskTemporalRankingMatch]
    limitations: list[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    status: AskStatus
    answer_type: AskAnswerType
    answer: str | None
    scope: AskResolvedScope
    citations: list[AskCitation]
    deterministic_facts: list[AskDeterministicFact]
    supporting_evidence: list[AskCitation]
    limitations: list[str]
    validation: AskValidation
    plan: AskPlan
    brief: AskAnswerBrief
    analysis: (
        AskNumericTableAnalysis
        | AskMultiEditionChangeRankingAnalysis
        | AskMultiEditionNumericAnalysis
        | AskMultiEditionPatternAnalysis
        | None
    ) = None
