import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getComparison, getComparisonItems, type Comparison, type ComparisonEvidence, type ComparisonItem } from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import type { TemporalAuthorityReference } from '../api/temporal'
import { Dialog } from './ui/Dialog'
import { CodeBlock, Disclosure } from './ui/Disclosure'
import { EvidenceList, EvidenceReference } from './ui/EvidenceReference'
import { StateMessage } from './ui/StateMessage'
import { Tag } from './ui/Tag'
import { changeTone, readable } from './ui/tone'

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function snapshotText(snapshot: Record<string, unknown>): string {
  const excerpt = text(snapshot.text_excerpt) ?? text(snapshot.excerpt)
  if (excerpt) return excerpt
  if (snapshot.raw_value !== undefined) {
    const prefix = [snapshot.row_key, snapshot.column].filter(Boolean).map(String).join(', ')
    return `${prefix}${prefix ? ': ' : ''}${String(snapshot.raw_value)}`
  }
  const headers = Array.isArray(snapshot.headers) ? snapshot.headers.filter((value): value is string => typeof value === 'string') : []
  if (headers.length) return `Columns: ${headers.join(', ')}`
  return JSON.stringify(snapshot)
}

function snapshotSection(snapshot: Record<string, unknown>): string | null {
  return text(snapshot.heading) ?? text(snapshot.caption)
}

const sideOrder: Record<string, number> = { SOURCE: 0, TARGET: 1 }

/** Side panel that resolves a temporal authority reference to its stored comparison evidence. */
export function TemporalEvidenceDrawer({ authority, documents, onClose }: { authority: TemporalAuthorityReference | null; documents: DocumentSummary[]; onClose: () => void }) {
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [item, setItem] = useState<ComparisonItem | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!authority) return
    let active = true
    setLoading(true)
    setError(null)
    setItem(null)
    Promise.all([getComparison(authority.comparison_id), getComparisonItems(authority.comparison_id)])
      .then(([nextComparison, items]) => {
        if (!active) return
        const resolved = items.find((candidate) => candidate.id === authority.comparison_item_id)
        if (!resolved) throw new Error('The referenced comparison item is no longer available.')
        setComparison(nextComparison)
        setItem(resolved)
      })
      .catch((reason) => {
        if (!active) return
        setComparison(null)
        setItem(null)
        setError(reason instanceof Error ? reason.message : 'Evidence is unavailable.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [authority])

  const evidence: ComparisonEvidence[] = item ? [...item.evidence.filter((value) => authority?.evidence_ids.includes(value.id))].sort((left, right) => (sideOrder[left.side] ?? 2) - (sideOrder[right.side] ?? 2)) : []
  const documentsById = new Map(documents.map((document) => [document.id, document]))
  const source = comparison ? documentsById.get(comparison.source_document_id) : undefined
  const target = comparison ? documentsById.get(comparison.target_document_id) : undefined

  return (
    <Dialog
      description={source && target ? `${source.year} → ${target.year}, stored comparison evidence` : 'Stored comparison evidence'}
      labelledBy="temporal-evidence-title"
      onClose={onClose}
      open={authority !== null}
      side
      title="Evidence"
    >
      {loading && <StateMessage kind="loading">Loading evidence…</StateMessage>}
      {error && <StateMessage kind="error">{error}</StateMessage>}
      {item && comparison && (
        <div className="grid gap-5">
          <div className="flex flex-wrap items-center gap-2">
            <Tag>{readable(item.item_type)}</Tag>
            <Tag tone={changeTone(item.change_type)}>{readable(item.change_type)}</Tag>
            <span className="font-mono text-xs text-muted">{item.alignment_method.toLowerCase().replaceAll('_', ' ')}</span>
            <Link className="ml-auto text-sm font-medium text-accent hover:underline" to={`/compare/${comparison.id}`}>
              Open comparison
            </Link>
          </div>
          {evidence.length === 0 ? (
            <StateMessage kind="empty">The referenced evidence is not attached to this item.</StateMessage>
          ) : (
            <EvidenceList>
              {evidence.map((value, index) => {
                const document = documentsById.get(value.document_id)
                return (
                  <EvidenceReference
                    excerpt={snapshotText(value.snapshot)}
                    index={index + 1}
                    key={value.id}
                    meta={{ side: value.side, title: document?.title, year: document?.year, pages: value.page_numbers, section: snapshotSection(value.snapshot) }}
                    scope="temporal-evidence"
                  >
                    {value.doc_item_refs.length > 0 && <p className="mt-1 break-all font-mono text-xs text-muted">{value.doc_item_refs.join(', ')}</p>}
                  </EvidenceReference>
                )
              })}
            </EvidenceList>
          )}
          <Disclosure summary="Technical details" technical>
            <CodeBlock>{JSON.stringify({ comparison_id: comparison.id, comparison_item_id: item.id, evidence_ids: authority?.evidence_ids, result: item.result, locators: evidence.map((value) => ({ id: value.id, locator: value.locator })) }, null, 2)}</CodeBlock>
          </Disclosure>
        </div>
      )}
    </Dialog>
  )
}
