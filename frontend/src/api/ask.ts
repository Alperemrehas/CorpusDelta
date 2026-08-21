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
