const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export type PairState = 'READY' | 'MISSING' | 'STALE_OR_INCOMPATIBLE'
export type StructuralKind = 'SECTION' | 'TABLE'
export type EvolutionEventType =
  | 'CONTINUED'
  | 'MODIFIED_ACROSS_EDITIONS'
  | 'ADDED'
  | 'REMOVED'
  | 'LINEAGE_BREAK'
export type NumericTrend = 'INCREASING' | 'DECREASING' | 'REVERSAL' | 'INDETERMINATE'
export type NumericKind = 'NUMBER' | 'PERCENT'

export interface TemporalAuthorityReference {
  comparison_id: string
  comparison_item_id: string
  evidence_ids: string[]
}

export interface TemporalEdition {
  document_id: string
  year: number
  snapshot_fingerprint: string
}

export interface TemporalPair {
  source_document_id: string
  source_year: number
  target_document_id: string
  target_year: number
  source_snapshot_fingerprint: string
  target_snapshot_fingerprint: string
  comparison_config_fingerprint: string
  comparison_id: string | null
  comparison_state: PairState
}

export interface TemporalTimeline {
  family_key: string
  editions: TemporalEdition[]
  pairs: TemporalPair[]
  temporal_plan_version: number
  temporal_plan_fingerprint: string
}

export interface StructuralTemporalPoint {
  document_id: string
  year: number
  entity_id: string
  kind: StructuralKind
  m4_change_type: string
  authority: TemporalAuthorityReference
}

export interface TemporalEvolutionEvent {
  event_type: EvolutionEventType
  year: number
  authority: TemporalAuthorityReference | null
}

export interface StructuralTemporalLineage {
  lineage_id: string
  kind: StructuralKind
  points: StructuralTemporalPoint[]
  events: TemporalEvolutionEvent[]
}

export interface NumericTemporalPoint {
  document_id: string
  year: number
  table_id: string
  value: string
  raw_value: unknown
  kind: NumericKind
  authority: TemporalAuthorityReference
}

export interface NumericTemporalSeries {
  series_id: string
  normalized_row_key: string
  normalized_column: string
  points: NumericTemporalPoint[]
  trend: NumericTrend
  authority: TemporalAuthorityReference[]
}

export interface TemporalLineageBreak {
  break_type: string
  source_document_id: string
  source_year: number
  target_document_id: string
  target_year: number
  reason: string
  authority: TemporalAuthorityReference | null
}

export interface TemporalLineage {
  family_key: string
  temporal_plan_fingerprint: string
  temporal_lineage_version: number
  temporal_lineage_fingerprint: string
  structural_lineages: StructuralTemporalLineage[]
  numeric_series: NumericTemporalSeries[]
  breaks: TemporalLineageBreak[]
}

export interface FamilyTemporalAnalysis {
  family_key: string
  timeline: TemporalTimeline
  lineage: TemporalLineage
}

export async function getFamilyTemporalAnalysis(familyKey: string): Promise<FamilyTemporalAnalysis> {
  const response = await fetch(`${apiBaseUrl}/api/temporal/families/${encodeURIComponent(familyKey)}`)
  const body = (await response.json()) as FamilyTemporalAnalysis & { detail?: string }
  if (!response.ok) throw new Error(body.detail ?? `Request failed with status ${response.status}`)
  return body
}
