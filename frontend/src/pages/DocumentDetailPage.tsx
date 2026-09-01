import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { deleteDocument, getDocument, retryDocument, type DocumentDetail } from '../api/documents'
import { generateEmbeddings, getEmbeddingStatus, type EmbeddingStatusResponse } from '../api/embeddings'
import { DocumentDetails } from '../components/DocumentDetails'
import { useDocuments } from '../context/DocumentsContext'

export function DocumentDetailPage() {
  const { documentId } = useParams(); const { refresh: refreshList } = useDocuments(); const navigate = useNavigate()
  const [detail, setDetail] = useState<DocumentDetail | null>(null); const [embedding, setEmbedding] = useState<EmbeddingStatusResponse | null>(null); const [error, setError] = useState<string | null>(null); const [retrying, setRetrying] = useState(false); const [removing, setRemoving] = useState(false); const [indexing, setIndexing] = useState(false)
  const refresh = useCallback(async () => { if (!documentId) return; try { const next = await getDocument(documentId); setDetail(next); setEmbedding(next.status === 'READY' ? await getEmbeddingStatus(documentId) : null); setError(null) } catch (reason) { setError(reason instanceof Error ? reason.message : 'Document unavailable') } }, [documentId])
  useEffect(() => { void refresh() }, [refresh])
  useEffect(() => { if (!detail || (!['UPLOADED', 'PROCESSING'].includes(detail.status) && embedding?.status !== 'PROCESSING')) return; const timer = window.setInterval(() => void refresh(), 3000); return () => window.clearInterval(timer) }, [detail, embedding, refresh])
  async function retry() { if (!documentId) return; setRetrying(true); setError(null); try { await retryDocument(documentId); await Promise.all([refresh(), refreshList()]) } catch (reason) { setError(reason instanceof Error ? reason.message : 'Document could not be retried') } finally { setRetrying(false) } }
  async function remove() { if (!documentId || !window.confirm('Remove this failed document attempt?')) return; setRemoving(true); setError(null); try { await deleteDocument(documentId); await refreshList(); void navigate('/documents') } catch (reason) { setError(reason instanceof Error ? reason.message : 'Document could not be removed'); setRemoving(false) } }
  async function index() { if (!documentId) return; setIndexing(true); try { setEmbedding(await generateEmbeddings(documentId)); await refresh() } finally { setIndexing(false) } }
  return <div><Link className="text-sm text-cyan-300" to="/documents">← All documents</Link>{error && <p className="mt-5 rounded-lg border border-rose-800 bg-rose-950/30 p-3 text-rose-200">{error}</p>}<div className="mt-5 max-w-3xl"><DocumentDetails document={detail} retrying={retrying} onRetry={() => void retry()} removing={removing} onRemove={() => void remove()} embeddingStatus={embedding} indexing={indexing} onIndex={() => void index()} /></div></div>
}
