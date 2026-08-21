const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export type ComparisonStatus = 'PENDING' | 'PROCESSING' | 'READY' | 'FAILED'
export type ChangeType = 'UNCHANGED' | 'MODIFIED' | 'ADDED' | 'REMOVED' | 'UNRESOLVED'

export interface Comparison {
  id: string
  source_document_id: string
  target_document_id: string
  comparison_type: 'TEMPORAL'
  status: ComparisonStatus
  semantic_fallback_available: boolean
  semantic_fallback_reason: string | null
  processing_phase: string | null
  summary: Record<string, unknown>
  error_message: string | null
}

export interface ComparisonEvidence {
  id: string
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

export interface ComparisonItem {
  id: string
  parent_item_id: string | null
  item_type: 'SECTION' | 'TABLE' | 'NUMERIC'
  alignment_method: string
  alignment_score: number | null
  change_type: ChangeType
  result: Record<string, unknown>
  evidence: ComparisonEvidence[]
}

async function parseResponse<T>(response: Response): Promise<T> {
  const body = (await response.json()) as T & { detail?: string | { message?: string } }
  if (!response.ok) {
    const detail = body.detail
    throw new Error(
      typeof detail === 'string' ? detail : detail?.message ?? `Request failed with status ${response.status}`,
    )
  }
  return body
}

export async function createComparison(documentA: string, documentB: string): Promise<Comparison> {
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/comparisons`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ document_a_id: documentA, document_b_id: documentB }),
    }),
  )
}

export async function getComparison(id: string): Promise<Comparison> {
  return parseResponse(await fetch(`${apiBaseUrl}/api/comparisons/${id}`))
}

export async function getComparisonItems(id: string): Promise<ComparisonItem[]> {
  const response = await parseResponse<{ items: ComparisonItem[] }>(
    await fetch(`${apiBaseUrl}/api/comparisons/${id}/items?limit=500`),
  )
  return response.items
}

export async function retryComparison(id: string): Promise<Comparison> {
  return parseResponse(await fetch(`${apiBaseUrl}/api/comparisons/${id}/process`, { method: 'POST' }))
}
