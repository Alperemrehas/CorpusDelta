import type { DocumentSummary, DocumentStatus } from '../api/documents'

const statusStyles: Record<DocumentStatus, string> = {
  UPLOADED: 'bg-sky-400/15 text-sky-300',
  PROCESSING: 'bg-amber-400/15 text-amber-300',
  READY: 'bg-emerald-400/15 text-emerald-300',
  FAILED: 'bg-rose-400/15 text-rose-300',
}

export function DocumentList({
  documents,
  selectedId,
  onSelect,
}: {
  documents: DocumentSummary[]
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  return (
    <section className="rounded-2xl border border-slate-700 bg-slate-900/70 p-6">
      <h2 className="text-xl font-semibold text-white">Documents</h2>
      <div className="mt-4 grid gap-3">
        {documents.length === 0 && <p className="text-sm text-slate-400">No documents uploaded.</p>}
        {documents.map((document) => (
          <button
            className={`flex items-center justify-between rounded-xl border p-4 text-left ${
              selectedId === document.id
                ? 'border-cyan-400 bg-cyan-400/5'
                : 'border-slate-700 bg-slate-950/40'
            }`}
            key={document.id}
            onClick={() => onSelect(document.id)}
          >
            <span>
              <span className="block font-medium text-white">{document.title}</span>
              <span className="mt-1 block text-sm text-slate-400">
                {document.family_key} · {document.year}
              </span>
            </span>
            <span className={`rounded-full px-3 py-1 font-mono text-xs ${statusStyles[document.status]}`}>
              {document.status}
            </span>
            {document.status === 'READY' && (
              <span className="ml-2 text-xs text-slate-400">Index: {document.embedding_status}</span>
            )}
          </button>
        ))}
      </div>
    </section>
  )
}
