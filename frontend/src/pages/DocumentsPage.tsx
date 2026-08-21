import { useNavigate } from 'react-router-dom'
import { DocumentList } from '../components/DocumentList'
import { DocumentUpload } from '../components/DocumentUpload'
import { useDocuments } from '../context/DocumentsContext'

export function DocumentsPage() {
  const { documents, loading, error, refresh } = useDocuments(); const navigate = useNavigate()
  return <div className="grid gap-6 lg:grid-cols-[0.9fr_1.1fr]"><DocumentUpload onUploaded={() => void refresh()} /><div>{loading && <p className="text-sm text-slate-400">Loading documents…</p>}{error && <p className="mb-4 rounded-lg border border-rose-800 bg-rose-950/30 p-3 text-sm text-rose-200">{error}</p>}<DocumentList documents={documents} selectedId={null} onSelect={(id) => void navigate(`/documents/${id}`)} /></div></div>
}
