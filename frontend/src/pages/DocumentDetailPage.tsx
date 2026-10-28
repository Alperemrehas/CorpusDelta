import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { deleteDocument, getDocument, retryDocument, type DocumentDetail } from '../api/documents'
import { generateEmbeddings, getEmbeddingStatus, type EmbeddingStatusResponse } from '../api/embeddings'
import { EmbeddingStatus } from '../components/EmbeddingStatus'
import { Button } from '../components/ui/Button'
import { CodeBlock, Disclosure } from '../components/ui/Disclosure'
import { Reading, Readout } from '../components/ui/Readout'
import { Section, Surface } from '../components/ui/Section'
import { StateMessage } from '../components/ui/StateMessage'
import { Tag } from '../components/ui/Tag'
import { readable, statusLabel, statusTone } from '../components/ui/tone'
import { useDocuments } from '../context/DocumentsContext'
import { familyLabel } from '../lib/families'
import { formatBytes, formatDateTime } from '../lib/format'

const statusDescriptions: Record<DocumentDetail['status'], string> = {
  UPLOADED: 'The file is stored and waiting for a worker to start ingestion.',
  PROCESSING: 'Structure, tables, and text are being extracted. This page refreshes on its own.',
  READY: 'Ingestion finished. The edition can take part in comparisons, evolution analysis, and questions.',
  FAILED: 'Ingestion failed. Retry it, or remove the attempt and upload the file again.',
}

function Fact({ label, children, mono = false }: { label: string; children: React.ReactNode; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`mt-0.5 break-words text-sm ${mono ? 'font-mono text-xs' : ''}`}>{children}</dd>
    </div>
  )
}

export function DocumentDetailPage() {
  const { documentId } = useParams()
  const { refresh: refreshList } = useDocuments()
  const navigate = useNavigate()
  const [detail, setDetail] = useState<DocumentDetail | null>(null)
  const [embedding, setEmbedding] = useState<EmbeddingStatusResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [retrying, setRetrying] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [indexing, setIndexing] = useState(false)

  const refresh = useCallback(async () => {
    if (!documentId) return
    try {
      const next = await getDocument(documentId)
      setDetail(next)
      setEmbedding(next.status === 'READY' ? await getEmbeddingStatus(documentId) : null)
      setError(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The document could not be loaded.')
    }
  }, [documentId])
  useEffect(() => {
    void refresh()
  }, [refresh])
  useEffect(() => {
    if (!detail || (!['UPLOADED', 'PROCESSING'].includes(detail.status) && embedding?.status !== 'PROCESSING')) return
    const timer = window.setInterval(() => void refresh(), 3000)
    return () => window.clearInterval(timer)
  }, [detail, embedding, refresh])

  async function retry() {
    if (!documentId) return
    setRetrying(true)
    setActionError(null)
    try {
      await retryDocument(documentId)
      await Promise.all([refresh(), refreshList()])
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : 'The document could not be retried.')
    } finally {
      setRetrying(false)
    }
  }

  async function remove() {
    if (!documentId || !window.confirm('Remove this failed document attempt? The file and its failed processing record are deleted.')) return
    setRemoving(true)
    setActionError(null)
    try {
      await deleteDocument(documentId)
      await refreshList()
      void navigate('/documents')
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : 'The document could not be removed.')
      setRemoving(false)
    }
  }

  async function index() {
    if (!documentId) return
    setIndexing(true)
    setActionError(null)
    try {
      setEmbedding(await generateEmbeddings(documentId))
      await refresh()
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : 'Indexing could not be started.')
    } finally {
      setIndexing(false)
    }
  }

  return (
    <div className="grid min-w-0 gap-6">
      <div>
        <Link className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline" to="/documents">
          <svg aria-hidden="true" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" viewBox="0 0 16 16">
            <path d="M10 3L5 8l5 5" />
          </svg>
          All documents
        </Link>
        {error && (
          <StateMessage className="mt-4" kind="error">
            {error}
          </StateMessage>
        )}
        {!detail && !error && (
          <StateMessage className="mt-4" kind="loading">
            Loading document…
          </StateMessage>
        )}
      </div>

      {detail && (
        <>
          <Surface>
            <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
              <div className="min-w-0">
                <h2 className="break-words text-2xl font-semibold tracking-tight">{detail.title}</h2>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
                  <span>
                    Edition <span className="font-mono tabular-nums text-graphite">{detail.year}</span>
                  </span>
                  <span>
                    Family{' '}
                    <Link className="text-accent hover:underline" to={`/documents#family-${detail.family_key}`}>
                      {familyLabel(detail.family_key)}
                    </Link>
                  </span>
                  <Tag tone={statusTone(detail.status)}>{statusLabel(detail.status)}</Tag>
                </p>
              </div>
              {detail.status === 'FAILED' && (
                <div className="flex flex-wrap gap-2">
                  <Button disabled={retrying || removing} onClick={() => void retry()} variant="primary">
                    {retrying ? 'Retrying…' : 'Retry ingestion'}
                  </Button>
                  <Button disabled={retrying || removing} onClick={() => void remove()} variant="danger">
                    {removing ? 'Removing…' : 'Remove failed attempt'}
                  </Button>
                </div>
              )}
            </div>
            {actionError && (
              <StateMessage className="mt-4" kind="error">
                {actionError}
              </StateMessage>
            )}
            <dl className="mt-4 grid gap-x-8 gap-y-4 border-t border-border pt-4 sm:grid-cols-2 lg:grid-cols-4">
              <Fact label="File">{detail.original_filename}</Fact>
              <Fact label="Size">{formatBytes(detail.file_size_bytes)}</Fact>
              <Fact label="Pages">{detail.page_count ?? 'Not known until ingestion finishes'}</Fact>
              <Fact label="Uploaded">{formatDateTime(detail.created_at)}</Fact>
            </dl>
          </Surface>

          <div className="grid min-w-0 gap-6 lg:grid-cols-2">
            <Section id="ingestion" title="Ingestion">
              <div className="grid gap-3">
                <div className="flex flex-wrap items-center gap-3">
                  <Tag tone={statusTone(detail.status)}>{statusLabel(detail.status)}</Tag>
                  {detail.processing_completed_at && <span className="font-mono text-xs text-muted">completed {formatDateTime(detail.processing_completed_at)}</span>}
                </div>
                <p className="measure text-sm text-muted">{statusDescriptions[detail.status]}</p>
                {detail.error_message && <StateMessage kind="error">{detail.error_message}</StateMessage>}
                <dl className="grid grid-cols-2 gap-x-6 gap-y-3 border-t border-border pt-3">
                  <Fact label="Started">{formatDateTime(detail.processing_started_at)}</Fact>
                  <Fact label="Completed">{formatDateTime(detail.processing_completed_at)}</Fact>
                </dl>
              </div>
            </Section>
            <Section id="semantic-index" title="Semantic index">
              {detail.status === 'READY' ? <EmbeddingStatus busy={indexing} onGenerate={() => void index()} status={embedding} /> : <StateMessage kind="empty">Indexing starts after ingestion is ready.</StateMessage>}
            </Section>
          </div>

          <Section description="Counts from ingestion. Section and table contents are inspected through comparisons, evolution, and questions." id="structure" title="Extracted structure">
            <Readout className="lg:grid-cols-3">
              <Reading label="Sections" value={detail.section_count} />
              <Reading label="Tables" value={detail.table_count} />
              <Reading label="Text chunks" note="units used for semantic retrieval" value={detail.chunk_count} />
            </Readout>
          </Section>

          <Disclosure summary="Technical details" technical>
            <dl className="mb-3 grid gap-x-6 gap-y-2 text-xs text-muted sm:grid-cols-2">
              <Fact label="Document id" mono>
                {detail.id}
              </Fact>
              <Fact label="Family key" mono>
                {detail.family_key}
              </Fact>
              <Fact label="Status" mono>
                {readable(detail.status)}
              </Fact>
              <Fact label="Updated" mono>
                {formatDateTime(detail.updated_at)}
              </Fact>
            </dl>
            <CodeBlock>{JSON.stringify({ document: detail, embedding }, null, 2)}</CodeBlock>
          </Disclosure>
        </>
      )}
    </div>
  )
}
