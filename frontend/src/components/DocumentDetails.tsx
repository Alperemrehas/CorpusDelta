import type { DocumentDetail } from '../api/documents'
import type { EmbeddingStatusResponse } from '../api/embeddings'
import { EmbeddingStatus } from './EmbeddingStatus'

export function DocumentDetails({
  document,
  retrying,
  onRetry,
  removing,
  onRemove,
  embeddingStatus,
  indexing,
  onIndex,
}: {
  document: DocumentDetail | null
  retrying: boolean
  onRetry: () => void
  removing: boolean
  onRemove: () => void
  embeddingStatus: EmbeddingStatusResponse | null
  indexing: boolean
  onIndex: () => void
}) {
  if (!document) {
    return (
      <section className="rounded-2xl border border-slate-700 bg-slate-900/70 p-6 text-slate-400">
        Select a document to inspect its metadata.
      </section>
    )
  }
  return (
    <section className="rounded-2xl border border-slate-700 bg-slate-900/70 p-6">
      <h2 className="text-xl font-semibold text-white">{document.title}</h2>
      <dl className="mt-5 grid grid-cols-2 gap-4 text-sm">
        <dt className="text-slate-400">Status</dt><dd>{document.status}</dd>
        <dt className="text-slate-400">File</dt><dd>{document.original_filename}</dd>
        <dt className="text-slate-400">Family / year</dt><dd>{document.family_key} / {document.year}</dd>
        <dt className="text-slate-400">Pages</dt><dd>{document.page_count ?? '—'}</dd>
        <dt className="text-slate-400">Sections</dt><dd>{document.section_count}</dd>
        <dt className="text-slate-400">Tables</dt><dd>{document.table_count}</dd>
        <dt className="text-slate-400">Chunks</dt><dd>{document.chunk_count}</dd>
      </dl>
      {document.error_message && (
        <p className="mt-5 rounded-lg bg-rose-400/10 p-3 text-sm text-rose-200">{document.error_message}</p>
      )}
      {document.status === 'FAILED' && (
        <div className="mt-5 flex gap-3">
          <button className="rounded-lg border border-cyan-700 px-4 py-2 text-sm text-cyan-200 disabled:opacity-50" onClick={onRetry} disabled={retrying || removing}>
            {retrying ? 'Retrying…' : 'Retry processing'}
          </button>
          <button className="rounded-lg border border-rose-800 px-4 py-2 text-sm text-rose-200 disabled:opacity-50" onClick={onRemove} disabled={retrying || removing}>
            {removing ? 'Removing…' : 'Remove failed attempt'}
          </button>
        </div>
      )}
      {document.status === 'READY' && (
        <EmbeddingStatus status={embeddingStatus} busy={indexing} onGenerate={onIndex} />
      )}
    </section>
  )
}
