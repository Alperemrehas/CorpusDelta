const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export type InterpretationLifecycleStatus = 'PENDING' | 'PROCESSING' | 'READY' | 'FAILED'
export type InterpretationCurrentness = 'CURRENT' | 'STALE' | 'UNKNOWN'
export type InterpretationProcessingPhase = 'PACKET_ANALYSIS' | 'SYNTHESIS'
export type InterpretationPacketType = 'SECTION' | 'TABLE_GROUP' | 'ADDED_REMOVED' | 'UNRESOLVED'
export type InterpretationAssessment = 'IMPROVEMENT' | 'REGRESSION' | 'MIXED' | 'NEUTRAL' | 'UNCERTAIN'
export type InterpretationMateriality = 'LOW' | 'MEDIUM' | 'HIGH' | 'UNKNOWN'
export type InterpretationConfidence = 'HIGH' | 'MEDIUM' | 'LOW'

export interface InterpretationClaim {
  statement: string
  comparison_item_ids: string[]
  evidence_ids: string[]
  numeric_fact_ids: string[]
  confidence: InterpretationConfidence
  caveat: string | null
}

export interface InterpretationContradiction {
  classification: 'NONE' | 'APPARENT_TENSION' | 'APPARENT_CONTRADICTION' | 'INSUFFICIENT_EVIDENCE'
  statement: string
  comparison_item_ids: string[]
  evidence_ids: string[]
  numeric_fact_ids: string[]
  confidence: InterpretationConfidence
  caveat: string | null
}

export interface Level1PacketInterpretation {
  schema_version: number
  packet_key: string
  headline: string
  assessment: InterpretationAssessment
  materiality: InterpretationMateriality
  claims: InterpretationClaim[]
  contradictions: InterpretationContradiction[]
  uncertainties: string[]
  limitations: string[]
}

export type Level2SynthesisScope = 'COMPLETE' | 'BOUNDED'

export interface Level2SynthesisCoverage {
  packets_available: number
  packets_included: number
  packets_omitted: number
  included_packet_keys: string[]
  omitted_packet_keys: string[]
  upstream_omitted_packet_count: number
  upstream_omitted_item_count: number
  // Deterministic observation-level coverage; null on legacy schema-v1 records.
  observations_available?: number | null
  observations_offered?: number | null
  observations_omitted?: number | null
  synthesis_scope?: Level2SynthesisScope | null
}

export interface Level2GroundedTheme {
  title: string
  observation_ids: string[]
}

export interface Level2ComparisonSynthesis {
  schema_version: number
  // Null for schema-v2 grounded synthesis: neither field is AI authority in that contract.
  headline: string | null
  overall_assessment: InterpretationAssessment | null
  major_themes: Array<string | Level2GroundedTheme>
  claims: InterpretationClaim[]
  contradictions: InterpretationContradiction[]
  uncertainties: string[]
  coverage: Level2SynthesisCoverage
  limitations: string[]
}

export interface InterpretationGroundedObservation {
  observation_id: string
  packet_key: string
  kind: 'CLAIM' | 'CONTRADICTION'
  statement: string
  confidence: InterpretationConfidence
  caveat: string | null
  contradiction_classification: Exclude<InterpretationContradiction['classification'], 'NONE'> | null
  evidence_reference_count: number
  numeric_reference_count: number
}

export interface InterpretationPacketProgress {
  total: number
  pending: number
  processing: number
  ready: number
  failed: number
}

export interface InterpretationProvenance {
  requested_model: string
  canonical_model: string | null
  model_digest: string | null
  deterministic_input_fingerprint: string | null
  interpretation_config_fingerprint: string | null
  prompt_contract_version: number
  output_schema_version: number
  packet_format_version: number
  selection_version: number
  temperature: number
  thinking_level: string
}

export interface InterpretationGenerationStatus {
  id: string
  status: InterpretationLifecycleStatus
  processing_phase: InterpretationProcessingPhase | null
  is_current: boolean
  supersedes_interpretation_id: string | null
  celery_task_id: string | null
  packet_progress: InterpretationPacketProgress
  provenance: InterpretationProvenance
  metrics: Record<string, unknown>
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface InterpretationStatusResponse {
  comparison_id: string
  comparison_status: InterpretationLifecycleStatus
  currentness: InterpretationCurrentness | null
  current: InterpretationGenerationStatus | null
  candidate: InterpretationGenerationStatus | null
}

export interface InterpretationTriggerResponse {
  interpretation_id: string
  status: InterpretationLifecycleStatus
  created: boolean
  enqueued: boolean
  reused_current: boolean
}

export interface InterpretationEvidence {
  id: string
  comparison_item_id: string
  side: 'SOURCE' | 'TARGET'
  document_id: string
  section_id: string | null
  table_id: string | null
  chunk_id: string | null
  page_numbers: number[]
  doc_item_refs: string[]
  locator: Record<string, unknown>
  snapshot: Record<string, unknown>
}

export interface InterpretationPacket {
  id: string
  packet_key: string
  packet_type: InterpretationPacketType
  sequence: number
  priority: number
  primary_comparison_item_id: string | null
  included_comparison_item_ids: string[]
  result: Level1PacketInterpretation
  evidence: InterpretationEvidence[]
  metrics: Record<string, unknown>
  completed_at: string | null
}

export interface InterpretationPacketList {
  items: InterpretationPacket[]
  total: number
  offset: number
  limit: number
}

export interface InterpretationResultResponse {
  comparison_id: string
  interpretation_id: string
  currentness: InterpretationCurrentness
  synthesis: Level2ComparisonSynthesis
  grounded_observations: InterpretationGroundedObservation[]
  provenance: InterpretationProvenance
  metrics: Record<string, unknown>
  packet_count: number
  completed_at: string
}

type ErrorBody = {
  detail?: string | { message?: string }
}

async function parseResponse<T>(response: Response): Promise<T> {
  const body = (await response.json()) as T & ErrorBody
  if (!response.ok) {
    const detail = body.detail
    throw new Error(
      typeof detail === 'string' ? detail : detail?.message ?? `Request failed with status ${response.status}`,
    )
  }
  return body
}

export async function getInterpretationStatus(comparisonId: string): Promise<InterpretationStatusResponse> {
  return parseResponse(await fetch(`${apiBaseUrl}/api/comparisons/${comparisonId}/interpretation/status`))
}

export async function getInterpretation(comparisonId: string): Promise<InterpretationResultResponse> {
  return parseResponse(await fetch(`${apiBaseUrl}/api/comparisons/${comparisonId}/interpretation`))
}

export async function getInterpretationPackets(
  comparisonId: string,
  offset = 0,
  limit = 6,
): Promise<InterpretationPacketList> {
  const params = new URLSearchParams({ offset: String(offset), limit: String(limit) })
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/comparisons/${comparisonId}/interpretation/packets?${params.toString()}`),
  )
}

export async function createInterpretation(
  comparisonId: string,
  force = false,
): Promise<InterpretationTriggerResponse> {
  const suffix = force ? '?force=true' : ''
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/comparisons/${comparisonId}/interpretation${suffix}`, { method: 'POST' }),
  )
}

export async function retryInterpretation(comparisonId: string): Promise<InterpretationTriggerResponse> {
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/comparisons/${comparisonId}/interpretation/process`, { method: 'POST' }),
  )
}
