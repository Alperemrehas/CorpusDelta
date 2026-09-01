import { useNavigate } from 'react-router-dom'
import { useState } from 'react'
import { deleteDocument, retryDocument } from '../api/documents'
import { DocumentList } from '../components/DocumentList'
import { DocumentUpload } from '../components/DocumentUpload'
import { useDocuments } from '../context/DocumentsContext'

export function DocumentsPage() {
  const { documents, loading, error, refresh } = useDocuments(); const navigate = useNavigate()
  const [retryingId, setRetryingId] = useState<string | null>(null); const [removingId, setRemovingId] = useState<string | null>(null); const [actionError, setActionError] = useState<string | null>(null)
  async function retry(id: string) { setRetryingId(id); setActionError(null); try { await retryDocument(id); await refresh() } catch (reason) { setActionError(reason instanceof Error ? reason.message : 'Document could not be retried') } finally { setRetryingId(null) } }
  async function remove(id: string) { if (!window.confirm('Remove this failed document attempt?')) return; setRemovingId(id); setActionError(null); try { await deleteDocument(id); await refresh() } catch (reason) { setActionError(reason instanceof Error ? reason.message : 'Document could not be removed') } finally { setRemovingId(null) } }
  return <div className="grid gap-6 lg:grid-cols-[0.9fr_1.1fr]"><DocumentUpload onUploaded={() => void refresh()} /><div>{loading && <p className="text-sm text-slate-400">Loading documents…</p>}{(error || actionError) && <p className="mb-4 rounded-lg border border-rose-800 bg-rose-950/30 p-3 text-sm text-rose-200">{actionError ?? error}</p>}<DocumentList documents={documents} selectedId={null} onSelect={(id) => void navigate(`/documents/${id}`)} onRetry={(id) => void retry(id)} onRemove={(id) => void remove(id)} retryingId={retryingId} removingId={removingId} /></div></div>
}
