export type DocumentStatus = 'UPLOADED' | 'PROCESSING' | 'READY' | 'FAILED'
export type EmbeddingStatus = 'PENDING' | 'PROCESSING' | 'READY' | 'FAILED'

export interface DocumentSummary {
  id: string
  title: string
  family_key: string
  year: number
  status: DocumentStatus
  error_message: string | null
  embedding_status: EmbeddingStatus
  file_size_bytes: number
  page_count: number | null
  created_at: string
  updated_at: string
}

export interface DocumentDetail extends DocumentSummary {
  original_filename: string
  error_message: string | null
  processing_started_at: string | null
  processing_completed_at: string | null
  section_count: number
  table_count: number
  chunk_count: number
}

export interface DocumentListResponse {
  items: DocumentSummary[]
  total: number
  offset: number
  limit: number
}

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

async function parseResponse<T>(response: Response): Promise<T> {
  const body = (await response.json()) as T & { detail?: string }
  if (!response.ok) {
    throw new Error(body.detail ?? `Request failed with status ${response.status}`)
  }
  return body
}

export async function listDocuments(): Promise<DocumentListResponse> {
  return parseResponse(await fetch(`${apiBaseUrl}/api/documents`))
}

export async function getDocument(documentId: string): Promise<DocumentDetail> {
  return parseResponse(await fetch(`${apiBaseUrl}/api/documents/${documentId}`))
}

export async function uploadDocument(form: FormData): Promise<DocumentSummary> {
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/documents`, {
      method: 'POST',
      body: form,
    }),
  )
}

export async function retryDocument(documentId: string): Promise<DocumentSummary> {
  return parseResponse(
    await fetch(`${apiBaseUrl}/api/documents/${documentId}/process`, { method: 'POST' }),
  )
}

export async function deleteDocument(documentId: string): Promise<void> {
  const response = await fetch(`${apiBaseUrl}/api/documents/${documentId}`, { method: 'DELETE' })
  if (!response.ok) {
    const body = (await response.json()) as { detail?: string }
    throw new Error(body.detail ?? `Request failed with status ${response.status}`)
  }
}
