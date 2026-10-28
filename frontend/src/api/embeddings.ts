import type { EmbeddingStatus } from './documents'

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

async function parseResponse<T>(response: Response): Promise<T> {
  const text = await response.text()
  let body: (T & { detail?: string }) | null = null
  try {
    body = text ? (JSON.parse(text) as T & { detail?: string }) : null
  } catch {
    body = null
  }
  if (!response.ok) {
    throw new Error(body?.detail ?? `The API returned status ${response.status}${response.statusText ? ` (${response.statusText})` : ''}.`)
  }
  if (body === null) throw new Error('The API returned an empty or invalid response.')
  return body
}

export interface EmbeddingStatusResponse {
  document_id: string
  status: EmbeddingStatus
  is_current: boolean
  model: string | null
  model_digest: string | null
  current_model_digest: string
  dimension: number | null
  embedded_chunks: number
  total_chunks: number
  error_message: string | null
  started_at: string | null
  completed_at: string | null
}

export interface SearchResult {
  rank: number
  similarity: number
  chunk_id: string
  document_id: string
  document_title: string
  family_key: string
  year: number
  section_title: string | null
  raw_text: string
  contextualized_text: string
  page_numbers: number[]
}

export async function getEmbeddingStatus(documentId: string): Promise<EmbeddingStatusResponse> {
  return parseResponse(await fetch(`${apiBaseUrl}/api/documents/${documentId}/embeddings/status`))
}

export async function generateEmbeddings(documentId: string): Promise<EmbeddingStatusResponse> {
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/documents/${documentId}/embeddings`, { method: 'POST' }),
  )
}

export async function semanticSearch(request: {
  query: string
  top_k: number
  document_ids?: string[]
  family_key?: string
  year?: number
}): Promise<{ results: SearchResult[] }> {
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    }),
  )
}
