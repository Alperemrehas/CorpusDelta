const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export type AskScopeMode = 'FAMILY' | 'DOCUMENTS' | 'ALL_DOCUMENTS'
export type AskAnswerType = 'DOCUMENT_EVIDENCE' | 'PAIRWISE_CHANGE' | 'TEMPORAL_EVOLUTION' | 'NUMERIC_TEMPORAL'
export type AskStatus = 'ANSWERED' | 'EVIDENCE_ONLY' | 'INSUFFICIENT_AUTHORITY'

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
