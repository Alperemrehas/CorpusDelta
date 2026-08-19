import type { DocumentDetail } from '../api/documents'
import type { EmbeddingStatusResponse } from '../api/embeddings'
import { EmbeddingStatus } from './EmbeddingStatus'

export function DocumentDetails({
  document,
  retrying,
  onRetry,
  embeddingStatus,
  indexing,
  onIndex,
}: {
  document: DocumentDetail | null
  retrying: boolean
  onRetry: () => void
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
        <button className="mt-5 rounded-lg border border-slate-600 px-4 py-2 text-sm" onClick={onRetry} disabled={retrying}>
          {retrying ? 'Retrying…' : 'Retry processing'}
        </button>
      )}
      {document.status === 'READY' && (
        <EmbeddingStatus status={embeddingStatus} busy={indexing} onGenerate={onIndex} />
      )}
    </section>
  )
}
