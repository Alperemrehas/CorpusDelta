import type { EmbeddingStatusResponse } from '../api/embeddings'
import { Button } from './ui/Button'
import { StateMessage } from './ui/StateMessage'
import { Tag } from './ui/Tag'
import { statusTone } from './ui/tone'

/** Semantic index readiness for one document, with the existing generate and retry actions. */
export function EmbeddingStatus({ status, busy, onGenerate }: { status: EmbeddingStatusResponse | null; busy: boolean; onGenerate: () => void }) {
  if (!status) return <StateMessage kind="empty">Index status becomes available once ingestion is ready.</StateMessage>
  const label = status.is_current ? 'Indexed' : status.status === 'READY' ? 'Re-index required' : status.status === 'PROCESSING' ? 'Indexing' : status.status === 'FAILED' ? 'Index failed' : 'Not indexed'
  const tone = status.is_current ? 'added' : status.status === 'READY' ? 'modified' : statusTone(status.status)
  const canAct = !status.is_current && status.status !== 'PROCESSING'
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <Tag tone={tone}>{label}</Tag>
        <span className="font-mono text-xs tabular-nums text-muted">
          {status.embedded_chunks} of {status.total_chunks} chunks
        </span>
      </div>
      <p className="measure text-sm text-muted">
        {status.is_current
          ? 'Semantic search and evidence retrieval use this index.'
          : status.status === 'READY'
            ? 'The index was built with a different model configuration. Rebuild it to use it for retrieval.'
            : status.status === 'PROCESSING'
              ? 'The index is being built. This page refreshes on its own.'
              : 'Build the semantic index to make this edition searchable.'}
      </p>
      {status.model && (
        <p className="font-mono text-xs text-muted">
          {status.model}
          {status.model_digest ? `, ${status.model_digest.slice(0, 12)}` : ''}
          {status.dimension ? `, ${status.dimension} dimensions` : ''}
        </p>
      )}
      {status.error_message && <StateMessage kind="error">{status.error_message}</StateMessage>}
      {canAct && (
        <div>
          <Button disabled={busy} onClick={onGenerate} variant={status.status === 'FAILED' ? 'secondary' : 'primary'}>
            {busy ? 'Starting…' : status.status === 'FAILED' ? 'Retry indexing' : status.status === 'READY' ? 'Rebuild index' : 'Build index'}
          </Button>
        </div>
      )}
    </div>
  )
}
