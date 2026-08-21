import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getDocument, retryDocument, type DocumentDetail } from '../api/documents'
import { generateEmbeddings, getEmbeddingStatus, type EmbeddingStatusResponse } from '../api/embeddings'
import { DocumentDetails } from '../components/DocumentDetails'
import { useDocuments } from '../context/DocumentsContext'

export function DocumentDetailPage() {
  const { documentId } = useParams(); const { refresh: refreshList } = useDocuments()
  const [detail, setDetail] = useState<DocumentDetail | null>(null); const [embedding, setEmbedding] = useState<EmbeddingStatusResponse | null>(null); const [error, setError] = useState<string | null>(null); const [retrying, setRetrying] = useState(false); const [indexing, setIndexing] = useState(false)
  const refresh = useCallback(async () => { if (!documentId) return; try { const next = await getDocument(documentId); setDetail(next); setEmbedding(next.status === 'READY' ? await getEmbeddingStatus(documentId) : null); setError(null) } catch (reason) { setError(reason instanceof Error ? reason.message : 'Document unavailable') } }, [documentId])
  useEffect(() => { void refresh() }, [refresh])
  useEffect(() => { if (!detail || (!['UPLOADED', 'PROCESSING'].includes(detail.status) && embedding?.status !== 'PROCESSING')) return; const timer = window.setInterval(() => void refresh(), 3000); return () => window.clearInterval(timer) }, [detail, embedding, refresh])
  async function retry() { if (!documentId) return; setRetrying(true); try { await retryDocument(documentId); await Promise.all([refresh(), refreshList()]) } finally { setRetrying(false) } }
  async function index() { if (!documentId) return; setIndexing(true); try { setEmbedding(await generateEmbeddings(documentId)); await refresh() } finally { setIndexing(false) } }
  return <div><Link className="text-sm text-cyan-300" to="/documents">← All documents</Link>{error && <p className="mt-5 rounded-lg border border-rose-800 bg-rose-950/30 p-3 text-rose-200">{error}</p>}<div className="mt-5 max-w-3xl"><DocumentDetails document={detail} retrying={retrying} onRetry={() => void retry()} embeddingStatus={embedding} indexing={indexing} onIndex={() => void index()} /></div></div>
}
