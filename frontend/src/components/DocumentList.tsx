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
  onRetry,
  onRemove,
  retryingId,
  removingId,
}: {
  documents: DocumentSummary[]
  selectedId: string | null
  onSelect: (id: string) => void
  onRetry: (id: string) => void
  onRemove: (id: string) => void
  retryingId: string | null
  removingId: string | null
}) {
  return (
    <section className="rounded-2xl border border-slate-700 bg-slate-900/70 p-6">
      <h2 className="text-xl font-semibold text-white">Documents</h2>
      <div className="mt-4 grid gap-3">
        {documents.length === 0 && <p className="text-sm text-slate-400">No documents uploaded.</p>}
        {documents.map((document) => (
          <div
            className={`flex items-center justify-between rounded-xl border p-4 text-left ${
              selectedId === document.id
                ? 'border-cyan-400 bg-cyan-400/5'
                : 'border-slate-700 bg-slate-950/40'
            }`}
            key={document.id}
          >
            <button className="min-w-0 flex-1 text-left" onClick={() => onSelect(document.id)}>
              <span className="block truncate font-medium text-white">{document.title}</span>
              <span className="mt-1 block text-sm text-slate-400">
                {document.family_key} · {document.year}
              </span>
              {document.status === 'FAILED' && document.error_message && (
                <span className="mt-2 block line-clamp-2 text-xs text-rose-200">{document.error_message}</span>
              )}
            </button>
            <div className="ml-4 flex shrink-0 flex-wrap items-center justify-end gap-2">
              <span className={`rounded-full px-3 py-1 font-mono text-xs ${statusStyles[document.status]}`}>
                {document.status}
              </span>
              {document.status === 'READY' && (
                <span className="text-xs text-slate-400">Index: {document.embedding_status}</span>
              )}
              {document.status === 'FAILED' && (
                <>
                  <button className="rounded-lg border border-cyan-700 px-3 py-1.5 text-xs text-cyan-200 disabled:opacity-50" disabled={retryingId === document.id || removingId === document.id} onClick={() => onRetry(document.id)}>
                    {retryingId === document.id ? 'Retrying…' : 'Retry'}
                  </button>
                  <button className="rounded-lg border border-rose-800 px-3 py-1.5 text-xs text-rose-200 disabled:opacity-50" disabled={retryingId === document.id || removingId === document.id} onClick={() => onRemove(document.id)}>
                    {removingId === document.id ? 'Removing…' : 'Remove'}
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
