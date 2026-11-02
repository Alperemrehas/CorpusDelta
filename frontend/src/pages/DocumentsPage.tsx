import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { deleteDocument, retryDocument, type DocumentSummary, type EmbeddingStatus } from '../api/documents'
import { DocumentUploadDialog } from '../components/DocumentUpload'
import { Button } from '../components/ui/Button'
import { Section, Surface } from '../components/ui/Section'
import { StateMessage } from '../components/ui/StateMessage'
import { TableFrame, td, tdNum, th, thNum, tr } from '../components/ui/Table'
import { Tag } from '../components/ui/Tag'
import { statusLabel, statusTone } from '../components/ui/tone'
import { useDocuments } from '../context/DocumentsContext'
import { familyLabel, sortEditions } from '../lib/families'
import { plural, yearRange } from '../lib/format'

const UNGROUPED = ''

const indexLabels: Record<EmbeddingStatus, string> = { PENDING: 'Not indexed', PROCESSING: 'Indexing', READY: 'Indexed', FAILED: 'Index failed' }

function IndexTag({ document }: { document: DocumentSummary }) {
  if (document.status !== 'READY') return <span className="text-muted">—</span>
  return <Tag tone={statusTone(document.embedding_status)}>{indexLabels[document.embedding_status]}</Tag>
}

function EditionRows({
  documents,
  busyId,
  onRetry,
  onRemove,
}: {
  documents: DocumentSummary[]
  busyId: string | null
  onRetry: (id: string) => void
  onRemove: (id: string) => void
}) {
  return (
    <tbody>
      {documents.map((document) => (
        <tr className={tr} key={document.id}>
          <th className={`${td} font-mono font-normal tabular-nums`} scope="row">
            {document.year}
          </th>
          <td className={`${td} min-w-48`}>
            <Link className="break-words font-medium text-graphite hover:text-accent hover:underline" to={`/documents/${document.id}`}>
              {document.title}
            </Link>
            {document.status === 'FAILED' && document.error_message && <p className="mt-0.5 line-clamp-2 text-xs text-removed">{document.error_message}</p>}
          </td>
          <td className={td}>
            <Tag tone={statusTone(document.status)}>{statusLabel(document.status)}</Tag>
          </td>
          <td className={td}>
            <IndexTag document={document} />
          </td>
          <td className={tdNum}>{document.page_count ?? '—'}</td>
          <td className={`${td} whitespace-nowrap`}>
            <span className="inline-flex items-center gap-3">
              <Link className="text-sm font-medium text-accent hover:underline" to={`/documents/${document.id}`}>
                Open
              </Link>
              {document.status === 'FAILED' && (
                <>
                  <Button disabled={busyId === document.id} onClick={() => onRetry(document.id)} size="sm">
                    {busyId === document.id ? 'Working…' : 'Retry'}
                  </Button>
                  <Button disabled={busyId === document.id} onClick={() => onRemove(document.id)} size="sm" variant="danger">
                    Remove
                  </Button>
                </>
              )}
            </span>
          </td>
        </tr>
      ))}
    </tbody>
  )
}

function EditionsHeader() {
  return (
    <thead>
      <tr>
        <th className={th} scope="col">Edition</th>
        <th className={th} scope="col">Document</th>
        <th className={th} scope="col">Ingestion</th>
        <th className={th} scope="col">Index</th>
        <th className={thNum} scope="col">Pages</th>
        <th className={th} scope="col">Actions</th>
      </tr>
    </thead>
  )
}

function familySummary(documents: DocumentSummary[]): string {
  const ready = documents.filter((document) => document.status === 'READY')
  const processing = documents.filter((document) => document.status === 'UPLOADED' || document.status === 'PROCESSING').length
  const failed = documents.filter((document) => document.status === 'FAILED').length
  const indexed = ready.filter((document) => document.embedding_status === 'READY').length
  const parts = [`${plural(documents.length, 'edition')}${documents.length ? `, ${yearRange(documents.map((document) => document.year))}` : ''}`, `${ready.length} ready`, `${indexed} indexed`]
  if (processing) parts.push(`${processing} processing`)
  if (failed) parts.push(`${failed} failed`)
  return `${parts.join(', ')}.`
}

export function DocumentsPage() {
  const { documents, loading, error, refresh } = useDocuments()
  const [query, setQuery] = useState('')
  const [uploadOpen, setUploadOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const groups = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const matching = needle ? documents.filter((document) => `${document.title} ${document.family_key} ${document.year}`.toLowerCase().includes(needle)) : documents
    const byFamily = new Map<string, DocumentSummary[]>()
    matching.forEach((document) => {
      const key = document.family_key?.trim() ? document.family_key : UNGROUPED
      byFamily.set(key, [...(byFamily.get(key) ?? []), document])
    })
    return Array.from(byFamily.entries())
      .map(([key, items]) => [key, sortEditions(items)] as const)
      .sort(([left], [right]) => (left === UNGROUPED ? 1 : right === UNGROUPED ? -1 : left.localeCompare(right)))
  }, [documents, query])

  const familyCount = new Set(documents.filter((document) => document.family_key?.trim()).map((document) => document.family_key)).size
  const readyCount = documents.filter((document) => document.status === 'READY').length

  async function retry(id: string) {
    setBusyId(id)
    setActionError(null)
    try {
      await retryDocument(id)
      await refresh()
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : 'The document could not be retried.')
    } finally {
      setBusyId(null)
    }
  }

  async function remove(id: string) {
    if (!window.confirm('Remove this failed document attempt? The file and its failed processing record are deleted.')) return
    setBusyId(id)
    setActionError(null)
    try {
      await deleteDocument(id)
      await refresh()
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : 'The document could not be removed.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="grid min-w-0 gap-6">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <p className="text-sm text-muted" role="status">
            {loading && documents.length === 0 ? 'Loading documents…' : documents.length ? `${plural(documents.length, 'document')} in ${plural(familyCount, 'family', 'families')}, ${readyCount} ready for analysis.` : 'No documents yet.'}
          </p>
          {notice && (
            <p className="mt-1 text-sm text-added" role="status">
              {notice}
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {documents.length > 0 && (
            <label className="sr-only" htmlFor="document-filter">
              Filter documents
            </label>
          )}
          {documents.length > 0 && <input className="field w-56 font-normal" id="document-filter" onChange={(event) => setQuery(event.target.value)} placeholder="Filter by title, family, or year" type="search" value={query} />}
          <Button onClick={() => setUploadOpen(true)} variant="primary">
            Add documents
          </Button>
        </div>
      </div>

      {error && <StateMessage kind="error">{error} Refresh the page once the API is reachable.</StateMessage>}
      {actionError && <StateMessage kind="error">{actionError}</StateMessage>}

      {!loading && !error && documents.length === 0 && (
        <Surface>
          <h2 className="text-lg font-semibold tracking-tight">Start a document family</h2>
          <p className="measure mt-1 text-sm text-muted">
            Upload the first edition of a recurring report and give it a family key. Every later edition with the same key joins that family, which is what comparisons and evolution analysis run on.
          </p>
          <Button className="mt-4" onClick={() => setUploadOpen(true)} variant="primary">
            Add the first document
          </Button>
        </Surface>
      )}

      {documents.length > 0 && groups.length === 0 && <StateMessage kind="empty">No documents match this filter.</StateMessage>}

      {groups.map(([key, items]) =>
        key === UNGROUPED ? (
          <Section description="These documents have no family key, so they cannot take part in comparisons or evolution analysis." flush id="family-ungrouped" key="ungrouped" title="Ungrouped">
            <TableFrame caption="Ungrouped documents" captionHidden>
              <EditionsHeader />
              <EditionRows busyId={busyId} documents={items} onRemove={(id) => void remove(id)} onRetry={(id) => void retry(id)} />
            </TableFrame>
          </Section>
        ) : (
          <Section
            aside={
              <>
                <span className="max-w-full break-all font-mono text-xs text-muted">{key}</span>
                <Link className="text-sm font-medium text-accent hover:underline" to={`/evolution/${encodeURIComponent(key)}`}>
                  View evolution
                </Link>
                <Link className="text-sm font-medium text-accent hover:underline" to={`/compare?family=${encodeURIComponent(key)}`}>
                  Compare editions
                </Link>
              </>
            }
            description={familySummary(items)}
            flush
            id={`family-${key}`}
            key={key}
            title={familyLabel(key)}
          >
            <TableFrame caption={`Editions of ${familyLabel(key)}`} captionHidden>
              <EditionsHeader />
              <EditionRows busyId={busyId} documents={items} onRemove={(id) => void remove(id)} onRetry={(id) => void retry(id)} />
            </TableFrame>
          </Section>
        ),
      )}

      <DocumentUploadDialog
        onClose={() => setUploadOpen(false)}
        onUploaded={(title) => {
          setUploadOpen(false)
          setNotice(`"${title}" was accepted and is being processed.`)
          void refresh()
        }}
        open={uploadOpen}
      />
    </div>
  )
}
