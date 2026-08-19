import type { EmbeddingStatusResponse } from '../api/embeddings'

export function EmbeddingStatus({
  status,
  busy,
  onGenerate,
}: {
  status: EmbeddingStatusResponse | null
  busy: boolean
  onGenerate: () => void
}) {
  if (!status) return null
  const label = status.is_current ? 'Indexed' : status.status === 'READY' ? 'Re-index required' : status.status
  return (
    <section className="mt-6 rounded-xl border border-slate-700 p-4">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h3 className="font-medium text-white">Semantic index</h3>
          <p className="mt-1 text-sm text-slate-400">
            {label} · {status.embedded_chunks}/{status.total_chunks} chunks
          </p>
          {status.model && <p className="mt-1 font-mono text-xs text-slate-500">{status.model} · {status.model_digest?.slice(0, 12)}</p>}
        </div>
        {!status.is_current && status.status !== 'PROCESSING' && (
          <button className="rounded-lg border border-cyan-500 px-3 py-2 text-sm text-cyan-200" disabled={busy} onClick={onGenerate}>
            {busy ? 'Enqueuing…' : status.status === 'FAILED' ? 'Retry indexing' : 'Generate embeddings'}
          </button>
        )}
      </div>
      {status.error_message && <p className="mt-3 text-sm text-rose-200">{status.error_message}</p>}
    </section>
  )
}
