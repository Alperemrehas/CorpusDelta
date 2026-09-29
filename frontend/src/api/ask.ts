const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export type AskScopeMode = 'FAMILY' | 'DOCUMENTS' | 'ALL_DOCUMENTS'
export type AskAnswerType = 'DOCUMENT_EVIDENCE' | 'PAIRWISE_CHANGE' | 'TEMPORAL_EVOLUTION' | 'NUMERIC_TEMPORAL'
export type AskStatus = 'ANSWERED' | 'EVIDENCE_ONLY' | 'INSUFFICIENT_AUTHORITY' | 'CLARIFICATION_REQUIRED' | 'UNSUPPORTED_REQUEST'

export type AskIntent = 'DOCUMENT_LOOKUP' | 'STRUCTURED_TABLE_LOOKUP' | 'PAIRWISE_CHANGE' | 'MULTI_EDITION_EVOLUTION' | 'NUMERIC_SERIES' | 'TEMPORAL_PATTERN' | 'CHANGE_RANKING' | 'AMBIGUOUS' | 'UNSUPPORTED'
export type AskAuthorityKind = 'DOCUMENT_EVIDENCE' | 'STRUCTURED_TABLE' | 'PAIRWISE_COMPARISON' | 'MULTI_EDITION_EVOLUTION' | 'NUMERIC_SERIES' | 'PATTERN_ANALYSIS' | 'CHANGE_RANKING'
export type AskTemporalScopeKind = 'SINGLE_EDITION' | 'LATEST_PAIR' | 'EXPLICIT_PAIR' | 'MULTI_EDITION' | 'UNSPECIFIED'
export type AskPlanStatus = 'READY' | 'CLARIFICATION_REQUIRED' | 'UNSUPPORTED'
export type AskPlanReason =
  | 'FAMILY_NOT_RESOLVED'
  | 'EDITION_NOT_AVAILABLE'
  | 'INSUFFICIENT_EDITIONS'
  | 'AMBIGUOUS_TEMPORAL_SCOPE'
  | 'AMBIGUOUS_METRIC'
  | 'AMBIGUOUS_ENTITY'
  | 'UNRESOLVED_REFERENCE'
  | 'UNSUPPORTED_TEMPORAL_SCOPE'
  | 'AUTHORITY_NOT_AVAILABLE'
  | 'NO_COMPARABLE_NUMERIC_SERIES'
  | 'NO_MATCHING_STRUCTURED_ROWS'
  | 'UNSUPPORTED_INTENT'

export interface AskPlan {
  intent: AskIntent
  intent_label: string
  authority: AskAuthorityKind
  authority_label: string
  temporal_scope: AskTemporalScopeKind
  temporal_scope_label: string
  family_key: string | null
  requested_editions: number[]
  resolved_editions: number[]
  document_ids: string[]
  entity_constraints: string[]
  metric_constraints: string[]
  pattern: string | null
  ranking_intent: string | null
  comparison_id: string | null
  status: AskPlanStatus
  reason: AskPlanReason | null
  execution_reason: AskPlanReason | null
  actionable_message: string | null
}

export type AskBriefShape =
  | 'DOCUMENT_EVIDENCE'
  | 'STRUCTURED_TABLE'
  | 'PAIRWISE_COMPARISON'
  | 'MULTI_EDITION_EVOLUTION'
  | 'NUMERIC_SERIES'
  | 'PATTERN_ANALYSIS'
  | 'CHANGE_RANKING'
  | 'CLARIFICATION'
  | 'UNSUPPORTED'
export type AskSalienceLabel =
  | 'LARGEST_INCREASE'
  | 'LARGEST_DECREASE'
  | 'LARGEST_ABSOLUTE_CHANGE'
  | 'REVERSAL'
  | 'PERSISTENT_INCREASE'
  | 'PERSISTENT_DECREASE'
  | 'ADDED'
  | 'REMOVED'
  | 'NOTABLE_CHANGE'
  | 'EVIDENCE_GAP'
export type AskBriefBlockKind =
  | 'KEY_CHANGES'
  | 'INCREASES_DECREASES'
  | 'ADDED_REMOVED_MODIFIED'
  | 'SOURCE_TARGET_EVIDENCE'
  | 'EDITION_TIMELINE'
  | 'TRANSITIONS'
  | 'STRUCTURAL_EVOLUTION'
  | 'EDITION_VALUES'
  | 'SERIES_CONTEXT'
  | 'PATTERN_MATCHES'
  | 'RANKED_CHANGES'
  | 'EXCERPTS'
  | 'TABLE_ROWS'
  | 'DOCUMENT_CONTEXT'

export interface AskBriefReference {
  analysis_kind: string | null
  table_item_id: string | null
  fact_ids: string[]
  series_ids: string[]
  match_ranks: number[]
  lineage_ids: string[]
}

export interface AskBriefFinding {
  finding_id: string
  statement: string
  salience: AskSalienceLabel[]
  citation_ids: string[]
  fact_ids: string[]
}

export interface AskBriefBlockItem {
  label: string
  detail: string | null
  value_display: string | null
  years: number[]
  salience: AskSalienceLabel[]
  citation_ids: string[]
  fact_ids: string[]
}

export interface AskBriefBlock {
  kind: AskBriefBlockKind
  title: string
  items: AskBriefBlockItem[]
  note: string | null
  reference: AskBriefReference | null
}

export interface AskBriefCoverage {
  editions_in_scope: number[]
  editions_represented: number[]
  missing_editions: number[]
  complete: boolean | null
  bounded: boolean
  counts: Record<string, number>
  summary: string
}

export interface AskAnswerBrief {
  brief_version: number
  shape: AskBriefShape
  headline: string
  direct_answer: string
  key_findings: AskBriefFinding[]
  blocks: AskBriefBlock[]
  analysis_kind: string | null
  evidence_ids: string[]
  coverage: AskBriefCoverage
  limitations: string[]
}

export interface AskCitation {
  citation_id: string
  authority_type: string
  document_id: string | null
  document_title: string | null
  year: number | null
  page_numbers: number[]
  excerpt: string
  section_title: string | null
  table_id: string | null
  comparison_id: string | null
  comparison_item_id: string | null
  evidence_id: string | null
  lineage_id: string | null
  numeric_series_id: string | null
  structured_data: Record<string, unknown> | null
}

export interface AskFact {
  fact_id: string
  fact_type: string
  statement: string
  value: string | null
  unit: string | null
  citation_ids: string[]
}

export type AskMetricCellState =
  | 'AUTHORITATIVE_CHANGE'
  | 'NO_M4_NUMERIC_ITEM'
  | 'BLANK_SOURCE'
  | 'BLANK_TARGET'
  | 'MISSING_ROW'
  | 'METRIC_NOT_AVAILABLE'

export interface AskAnalysisEvidenceReference {
  evidence_id: string
  side: string
  document_id: string
  page_numbers: number[]
}

export interface AskMetricCell {
  fact_id: string
  state: AskMetricCellState
  normalized_row_key: string
  metric: string
  source_raw: unknown
  target_raw: unknown
  source_value: string | null
  target_value: string | null
  absolute_delta: string | null
  absolute_delta_display: string | null
  relative_percentage_change: string | null
  relative_percentage_change_display: string | null
  percentage_point_delta: string | null
  percentage_point_delta_display: string | null
  numeric_kind: string | null
  comparison_item_id: string | null
  evidence: AskAnalysisEvidenceReference[]
}

export interface AskAnalyticalRow {
  normalized_key: string
  display_label: string
  metrics: AskMetricCell[]
}

export interface AskKeyChange {
  fact_id: string
  metric: string
  normalized_row_key: string
  display_label: string
  source_value: string
  target_value: string
  absolute_delta: string
  absolute_delta_display: string
  relative_percentage_change_display: string | null
  percentage_point_delta_display: string | null
  direction: 'INCREASED' | 'DECREASED'
  comparison_item_id: string
}

export interface AskAnalyticalPredicateGroup {
  alternatives: { metric: string; operator: 'INCREASED' | 'DECREASED' }[]
}

export interface AskTableProjection {
  table_item_id: string
  source_table_id: string
  target_table_id: string
  dimension_labels: string[]
  requested_metrics: string[]
  available_metrics: string[]
  unavailable_metrics: string[]
  predicate_groups: AskAnalyticalPredicateGroup[]
  citation_ids: string[]
  deterministic_summary: string
  coverage: {
    total_rows: number
    matched_rows: number
    returned_rows: number
    omitted_rows: number
    truncated: boolean
    authoritative_cells: number
    unavailable_cells: number
    increase_counts: Record<string, number>
    decrease_counts: Record<string, number>
  }
  rows: AskAnalyticalRow[]
  key_changes: AskKeyChange[]
}

export interface AskNumericTableAnalysis {
  kind: 'NUMERIC_TABLE_COMPARISON'
  comparison_id: string
  source_document_id: string
  target_document_id: string
  source_year: number
  target_year: number
  selected_table_item_id: string
  deterministic_summary: string
  tables: AskTableProjection[]
}

export interface AskTemporalNumericPoint {
  document_id: string
  year: number
  table_id: string
  value: string
  raw_value: unknown
  numeric_kind: 'NUMBER' | 'PERCENT'
  comparison_id: string
  comparison_item_id: string
  evidence: AskAnalysisEvidenceReference[]
  citation_ids: string[]
}

export interface AskTemporalNumericSegment {
  series_id: string
  normalized_row_key: string
  normalized_column: string
  first_year: number
  last_year: number
  trend: 'INCREASING' | 'DECREASING' | 'REVERSAL' | 'INDETERMINATE'
  numeric_kind: 'NUMBER' | 'PERCENT'
  points: AskTemporalNumericPoint[]
}

export interface AskTemporalBoundary {
  break_type: string
  source_year: number
  target_year: number
  reason: string
  comparison_id: string | null
  comparison_item_id: string | null
  evidence_ids: string[]
}

export interface AskMultiEditionNumericAnalysis {
  kind: 'MULTI_EDITION_NUMERIC_ANALYSIS'
  family_key: string
  entity_label: string
  metric_label: string
  temporal_plan_version: number
  temporal_plan_fingerprint: string
  temporal_lineage_version: number
  temporal_lineage_fingerprint: string
  deterministic_summary: string
  citation_ids: string[]
  coverage: {
    editions_in_scope: number[]
    editions_represented: number[]
    missing_editions: number[]
    segment_count: number
    continuity_complete: boolean
  }
  segments: AskTemporalNumericSegment[]
  boundaries: AskTemporalBoundary[]
}

export type AskTemporalPattern = 'CONSISTENTLY_INCREASING' | 'CONSISTENTLY_DECREASING' | 'REVERSAL'

export interface AskTemporalPatternMatch {
  entity_label: string
  metric_label: string
  trend: 'INCREASING' | 'DECREASING' | 'REVERSAL' | 'INDETERMINATE'
  coverage: AskMultiEditionNumericAnalysis['coverage']
  segment: AskTemporalNumericSegment
  citation_ids: string[]
}

export interface AskMultiEditionPatternAnalysis {
  kind: 'MULTI_EDITION_PATTERN_ANALYSIS'
  family_key: string
  requested_pattern: AskTemporalPattern
  metric_label: string | null
  temporal_plan_version: number
  temporal_plan_fingerprint: string
  temporal_lineage_version: number
  temporal_lineage_fingerprint: string
  deterministic_summary: string
  citation_ids: string[]
  coverage: {
    editions_in_scope: number[]
    total_series: number
    grouped_identities: number
    eligible_continuous_identities: number
    matched_identities: number
    returned_identities: number
    omitted_identities: number
    truncated: boolean
    excluded_discontinuous_or_incomplete: number
  }
  matches: AskTemporalPatternMatch[]
  limitations: string[]
}

export type AskTemporalRankingIntent = 'LARGEST_INCREASE' | 'LARGEST_DECREASE' | 'LARGEST_ABSOLUTE_CHANGE'

export interface AskTemporalRankingMatch {
  rank: number
  entity_label: string
  metric_label: string
  first_year: number
  latest_year: number
  first_value: string
  latest_value: string
  signed_delta: string
  signed_delta_display: string
  absolute_delta: string
  absolute_delta_display: string
  numeric_kind: 'NUMBER' | 'PERCENT'
  trend: 'INCREASING' | 'DECREASING' | 'REVERSAL' | 'INDETERMINATE'
  coverage: AskMultiEditionNumericAnalysis['coverage']
  segment: AskTemporalNumericSegment
  citation_ids: string[]
}

export interface AskMultiEditionChangeRankingAnalysis {
  kind: 'MULTI_EDITION_CHANGE_RANKING'
  family_key: string
  ranking_intent: AskTemporalRankingIntent
  metric_label: string
  temporal_plan_version: number
  temporal_plan_fingerprint: string
  temporal_lineage_version: number
  temporal_lineage_fingerprint: string
  deterministic_summary: string
  citation_ids: string[]
  coverage: {
    editions_in_scope: number[]
    total_series: number
    grouped_identities: number
    eligible_continuous_identities: number
    ranked_identities: number
    returned_identities: number
    omitted_identities: number
    truncated: boolean
    excluded_discontinuous_or_incomplete: number
    excluded_invalid_numeric: number
  }
  matches: AskTemporalRankingMatch[]
  limitations: string[]
}

export interface AskResponse {
  status: AskStatus
  answer_type: AskAnswerType
  answer: string | null
  scope: { mode: AskScopeMode; family_key: string | null; document_ids: string[]; years: number[] }
  citations: AskCitation[]
  deterministic_facts: AskFact[]
  supporting_evidence: AskCitation[]
  limitations: string[]
  validation: { state: 'VALIDATED' | 'MODEL_UNAVAILABLE' | 'VALIDATION_FAILED'; technical_issues: string[] }
  analysis: AskNumericTableAnalysis | AskMultiEditionNumericAnalysis | AskMultiEditionPatternAnalysis | AskMultiEditionChangeRankingAnalysis | null
  plan: AskPlan
  brief: AskAnswerBrief
}

export async function askCorpusDelta(request: {
  question: string
  scope: { mode: AskScopeMode; family_key?: string; document_ids?: string[]; years?: number[] }
}): Promise<AskResponse> {
  const response = await fetch(`${apiBaseUrl}/api/ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
  const body = (await response.json()) as AskResponse & { detail?: string }
  if (!response.ok) throw new Error(body.detail ?? `Request failed with status ${response.status}`)
  return body
}
