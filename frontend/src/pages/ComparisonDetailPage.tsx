import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getComparison, getComparisonItems, retryComparison, type Comparison, type ComparisonEvidence, type ComparisonItem } from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import { AIInterpretation } from '../components/AIInterpretation'
import { Button } from '../components/ui/Button'
import { CodeBlock, Disclosure } from '../components/ui/Disclosure'
import { EvidenceList, EvidenceReference } from '../components/ui/EvidenceReference'
import { Section, Surface } from '../components/ui/Section'
import { StateMessage } from '../components/ui/StateMessage'
import { Pagination, TableFrame, td, tdMono, tdNum, th, thNum, tr } from '../components/ui/Table'
import { Tag } from '../components/ui/Tag'
import { changeTone, readable, statusLabel, statusTone } from '../components/ui/tone'
import { useDocuments } from '../context/DocumentsContext'

const PAGE_SIZE = 25
type Kind = 'SECTION' | 'TABLE' | 'NUMERIC'

const kindTitles: Record<Kind, string> = { SECTION: 'Section changes', TABLE: 'Table changes', NUMERIC: 'Numeric findings' }
const kindNouns: Record<Kind, string> = { SECTION: 'section', TABLE: 'table', NUMERIC: 'numeric cell' }
const changeOrder = ['MODIFIED', 'ADDED', 'REMOVED', 'UNRESOLVED', 'UNCHANGED']

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((entry): entry is string => typeof entry === 'string') : []
}

function count(summary: Record<string, unknown>, key: string): number | null {
  const value = summary[key]
  return typeof value === 'number' ? value : null
}

function plural(value: number, singular: string, pluralForm = `${singular}s`): string {
  return `${value} ${value === 1 ? singular : pluralForm}`
}

function snapshotText(snapshot: Record<string, unknown>): string {
  const excerpt = text(snapshot.text_excerpt) ?? text(snapshot.excerpt)
  if (excerpt) return excerpt
  if (snapshot.raw_value !== undefined) {
    const prefix = [snapshot.row_key, snapshot.column].filter(Boolean).map(String).join(', ')
    return `${prefix}${prefix ? ': ' : ''}${String(snapshot.raw_value)}`
  }
  const headers = stringList(snapshot.headers)
  if (headers.length) return `Columns: ${headers.join(', ')}`
  return JSON.stringify(snapshot)
}

function snapshotSection(snapshot: Record<string, unknown>): string | null {
  return text(snapshot.heading) ?? text(snapshot.caption)
}

function itemLabel(item: ComparisonItem): string {
  const result = item.result
  if (item.item_type === 'SECTION') {
    const targetPath = stringList(result.target_path)
    const path = targetPath.length ? targetPath : stringList(result.source_path)
    if (path.length) return path[path.length - 1]
    return item.evidence.map((evidence) => text(evidence.snapshot.heading)).find(Boolean) ?? 'Section'
  }
  if (item.item_type === 'TABLE') {
    const caption = item.evidence.map((evidence) => text(evidence.snapshot.caption)).find(Boolean)
    if (caption) return caption
    const sourceHeaders = stringList(result.source_headers)
    const headers = sourceHeaders.length ? sourceHeaders : stringList(result.target_headers)
    return headers.length ? headers.slice(0, 4).join(', ') : 'Table'
  }
  return [text(result.row_key), text(result.column)].filter(Boolean).join(', ') || 'Numeric cell'
}

function itemDetail(item: ComparisonItem): string {
  const result = item.result
  if (item.item_type === 'SECTION') {
    const flags = result.structural_changes
    const parts: string[] = []
    if (flags && typeof flags === 'object') {
      const record = flags as Record<string, unknown>
      if (record.heading_changed) parts.push('heading')
      if (record.level_changed) parts.push('level')
      if (record.position_changed) parts.push('position')
    }
    if (result.prose_changed) parts.push('prose')
    return parts.length ? `${parts.join(', ')} changed` : item.change_type === 'UNCHANGED' ? 'No change' : ''
  }
  if (item.item_type === 'TABLE') {
    const parts: string[] = []
    const added = stringList(result.added_columns).length
    const removed = stringList(result.removed_columns).length
    if (added) parts.push(plural(added, 'column') + ' added')
    if (removed) parts.push(plural(removed, 'column') + ' removed')
    if (result.row_count_changed) parts.push('row count changed')
    if (typeof result.numeric_changes === 'number' && result.numeric_changes > 0) parts.push(plural(result.numeric_changes, 'numeric change'))
    else if (result.value_data_changed) parts.push('values changed')
    return parts.length ? parts.join(', ') : item.change_type === 'UNCHANGED' ? 'No change' : ''
  }
  return ''
}

function numericText(value: unknown): string {
  return value === null || value === undefined || value === '' ? '—' : String(value)
}

function sortEvidence(evidence: ComparisonEvidence[]): ComparisonEvidence[] {
  const order: Record<string, number> = { SOURCE: 0, TARGET: 1 }
  return [...evidence].sort((left, right) => (order[left.side] ?? 2) - (order[right.side] ?? 2) || (left.page_numbers[0] ?? 0) - (right.page_numbers[0] ?? 0))
}

function FindingsTable({ kind, items, documents }: { kind: Kind; items: ComparisonItem[]; documents: DocumentSummary[] }) {
  const [page, setPage] = useState(0)
  const [hideUnchanged, setHideUnchanged] = useState(false)
  const [open, setOpen] = useState<Set<string>>(() => new Set())
  const documentsById = useMemo(() => new Map(documents.map((document) => [document.id, document])), [documents])
  const visible = useMemo(() => (hideUnchanged ? items.filter((item) => item.change_type !== 'UNCHANGED') : items), [hideUnchanged, items])
  const pageCount = Math.max(1, Math.ceil(visible.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount - 1)
  const rows = visible.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE)
  const tally = changeOrder
    .map((change) => [change, items.filter((item) => item.change_type === change).length] as const)
    .filter(([, total]) => total > 0)
    .map(([change, total]) => `${total} ${change.toLowerCase()}`)
    .join(', ')
  const numeric = kind === 'NUMERIC'
  const columnCount = numeric ? 8 : 6

  function toggle(id: string) {
    setOpen((previous) => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <Section
      aside={
        items.some((item) => item.change_type === 'UNCHANGED') ? (
          <label className="flex items-center gap-2 text-xs text-muted">
            <input checked={hideUnchanged} className="h-3.5 w-3.5 accent-graphite" onChange={(event) => { setHideUnchanged(event.target.checked); setPage(0) }} type="checkbox" />
            Hide unchanged
          </label>
        ) : undefined
      }
      description={items.length ? `${plural(items.length, `aligned ${kindNouns[kind]}`)}: ${tally}.` : undefined}
      flush
      id={`findings-${kind.toLowerCase()}`}
      title={kindTitles[kind]}
    >
      {items.length === 0 && <StateMessage className="px-5 py-4" kind="empty">No {kindNouns[kind]} findings in this comparison.</StateMessage>}
      {items.length > 0 && visible.length === 0 && <StateMessage className="px-5 py-4" kind="empty">Every {kindNouns[kind]} is unchanged.</StateMessage>}
      {visible.length > 0 && (
        <>
          <TableFrame caption={kindTitles[kind]} captionHidden>
            <thead>
              <tr>
                <th className={th} scope="col">Change</th>
                <th className={th} scope="col">{numeric ? 'Row and column' : kind === 'TABLE' ? 'Table' : 'Section'}</th>
                {numeric ? (
                  <>
                    <th className={thNum} scope="col">Source</th>
                    <th className={thNum} scope="col">Target</th>
                    <th className={thNum} scope="col">Difference</th>
                  </>
                ) : (
                  <th className={th} scope="col">What changed</th>
                )}
                <th className={th} scope="col">Method</th>
                <th className={thNum} scope="col">Score</th>
                <th className={th} scope="col">Evidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => {
                const expanded = open.has(item.id)
                const relative = text(item.result.relative_percentage_change)
                return (
                  <Fragment key={item.id}>
                    <tr className={`${tr} ${expanded ? 'bg-accent-tint/40' : ''}`}>
                      <td className={td}>
                        <Tag tone={changeTone(item.change_type)}>{readable(item.change_type)}</Tag>
                      </td>
                      <td className={`${td} min-w-40 break-words`}>{itemLabel(item)}</td>
                      {numeric ? (
                        <>
                          <td className={tdNum}>{numericText(item.result.source_value)}</td>
                          <td className={tdNum}>{numericText(item.result.target_value)}</td>
                          <td className={tdNum}>
                            {numericText(item.result.absolute_delta)}
                            {relative && <span className="ml-2 text-xs text-muted">{relative}%</span>}
                          </td>
                        </>
                      ) : (
                        <td className={`${td} text-muted`}>{itemDetail(item)}</td>
                      )}
                      <td className={`${tdMono} whitespace-nowrap text-muted`}>{item.alignment_method.toLowerCase().replaceAll('_', ' ')}</td>
                      <td className={tdNum}>{item.alignment_score !== null ? item.alignment_score.toFixed(3) : '—'}</td>
                      <td className={`${td} whitespace-nowrap`}>
                        <Button aria-controls={`finding-${item.id}`} aria-expanded={expanded} onClick={() => toggle(item.id)} size="sm" variant="quiet">
                          {plural(item.evidence.length, 'reference')}
                        </Button>
                      </td>
                    </tr>
                    {expanded && (
                      <tr id={`finding-${item.id}`}>
                        <td className="border-b border-border bg-surface-2 px-4 py-4" colSpan={columnCount}>
                          <EvidenceList>
                            {sortEvidence(item.evidence).map((evidence, index) => {
                              const document = documentsById.get(evidence.document_id)
                              return (
                                <EvidenceReference
                                  excerpt={snapshotText(evidence.snapshot)}
                                  index={index + 1}
                                  key={evidence.id}
                                  meta={{ side: evidence.side, title: document?.title, year: document?.year, pages: evidence.page_numbers, section: snapshotSection(evidence.snapshot) }}
                                  scope={`finding-${item.id}`}
                                />
                              )
                            })}
                          </EvidenceList>
                          <Disclosure className="mt-3" summary="Finding details" technical>
                            <CodeBlock>{JSON.stringify({ id: item.id, alignment_method: item.alignment_method, alignment_score: item.alignment_score, result: item.result, evidence: item.evidence }, null, 2)}</CodeBlock>
                          </Disclosure>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </TableFrame>
          <Pagination className="px-4 py-3" label={`${kindTitles[kind]} pages`} onPage={setPage} page={safePage} pageCount={pageCount} />
        </>
      )}
    </Section>
  )
}

export function ComparisonDetailPage() {
  const { comparisonId } = useParams()
  const { documents } = useDocuments()
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [items, setItems] = useState<ComparisonItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(async () => {
    if (!comparisonId) return
    try {
      const next = await getComparison(comparisonId)
      setComparison(next)
      if (next.status === 'READY') setItems(await getComparisonItems(next.id))
      setError(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Comparison is unavailable.')
    }
  }, [comparisonId])
  useEffect(() => {
    void load()
  }, [load])
  useEffect(() => {
    if (!comparison || !['PENDING', 'PROCESSING'].includes(comparison.status)) return
    const timer = window.setInterval(() => void load(), 2500)
    return () => window.clearInterval(timer)
  }, [comparison, load])

  const source = documents.find((value) => value.id === comparison?.source_document_id)
  const target = documents.find((value) => value.id === comparison?.target_document_id)
  const groups = useMemo(
    () => ({
      SECTION: items.filter((item) => item.item_type === 'SECTION'),
      TABLE: items.filter((item) => item.item_type === 'TABLE'),
      NUMERIC: items.filter((item) => item.item_type === 'NUMERIC'),
      UNRESOLVED: items.filter((item) => item.change_type === 'UNRESOLVED'),
    }),
    [items],
  )

  async function retry() {
    if (!comparison) return
    setComparison(await retryComparison(comparison.id))
  }

  const running = comparison ? ['PENDING', 'PROCESSING'].includes(comparison.status) : false
  const sectionsModified = comparison ? (count(comparison.summary, 'modified_sections') ?? groups.SECTION.filter((item) => item.change_type === 'MODIFIED').length) : 0
  const tablesChanged = comparison ? (count(comparison.summary, 'modified_tables') ?? groups.TABLE.filter((item) => item.change_type !== 'UNCHANGED').length) : 0
  const numericChanges = comparison ? (count(comparison.summary, 'numeric_changes') ?? groups.NUMERIC.length) : 0

  return (
    <div className="grid min-w-0 gap-6">
      <div>
        <Link className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline" to="/compare">
          <svg aria-hidden="true" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" viewBox="0 0 16 16">
            <path d="M10 3L5 8l5 5" />
          </svg>
          New comparison
        </Link>
        {error && (
          <StateMessage className="mt-4" kind="error">
            {error}
          </StateMessage>
        )}
        {!comparison && !error && (
          <StateMessage className="mt-4" kind="loading">
            Loading comparison…
          </StateMessage>
        )}
        {comparison && (
          <Surface className="mt-4">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <h2 className="text-2xl font-semibold tabular-nums tracking-tight">
                {source?.year ?? '—'} <span aria-hidden="true" className="font-normal text-muted">→</span>
                <span className="sr-only">to</span> {target?.year ?? '—'}
              </h2>
              <Tag tone={statusTone(comparison.status)}>{statusLabel(comparison.status)}</Tag>
              {running && comparison.processing_phase && <span className="text-xs text-muted">{readable(comparison.processing_phase)}</span>}
            </div>
            <dl className="mt-4 grid gap-x-8 gap-y-4 border-t border-border pt-4 sm:grid-cols-2">
              {([
                ['Source', source],
                ['Target', target],
              ] as const).map(([side, document]) => (
                <div className="min-w-0" key={side}>
                  <dt className="text-xs font-medium text-muted">{side}</dt>
                  <dd className="mt-0.5 break-words font-medium">{document ? document.title : 'Document unavailable'}</dd>
                  {document && (
                    <dd className="mt-0.5 font-mono text-xs tabular-nums text-muted">
                      {document.year}
                      {document.page_count !== null ? `, ${plural(document.page_count, 'page')}` : ''}
                      {`, ${statusLabel(document.status).toLowerCase()}`}
                    </dd>
                  )}
                </div>
              ))}
            </dl>
            {comparison.status === 'READY' && (
              <div className="mt-4 border-t border-border pt-4">
                <p className="measure text-base leading-6">
                  {plural(sectionsModified, 'section')} modified, {plural(tablesChanged, 'table')} changed, {plural(numericChanges, 'numeric change')}.{' '}
                  {groups.UNRESOLVED.length ? `${plural(groups.UNRESOLVED.length, 'item')} could not be resolved and need review.` : 'Every item was resolved.'}
                </p>
              </div>
            )}
            {running && (
              <StateMessage className="mt-4" kind="loading">
                Comparison is running. This page refreshes on its own.
              </StateMessage>
            )}
            {comparison.status === 'FAILED' && (
              <div className="mt-4 grid gap-3">
                <StateMessage kind="error">{comparison.error_message ?? 'The comparison failed before producing findings.'}</StateMessage>
                <div>
                  <Button onClick={() => void retry()}>Retry comparison</Button>
                </div>
              </div>
            )}
          </Surface>
        )}
      </div>

      {comparison?.status === 'READY' && (
        <>
          <FindingsTable documents={documents} items={groups.SECTION} kind="SECTION" />
          <FindingsTable documents={documents} items={groups.TABLE} kind="TABLE" />
          <FindingsTable documents={documents} items={groups.NUMERIC} kind="NUMERIC" />
          <AIInterpretation comparison={comparison} documents={documents} />
          <Disclosure summary="Comparison technical details" technical>
            <CodeBlock>{JSON.stringify(comparison, null, 2)}</CodeBlock>
          </Disclosure>
        </>
      )}
    </div>
  )
}
