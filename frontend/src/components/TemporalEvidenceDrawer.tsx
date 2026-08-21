import { useEffect, useState } from 'react'
import { getComparison, getComparisonItems, type Comparison, type ComparisonItem } from '../api/comparisons'
import type { TemporalAuthorityReference } from '../api/temporal'

function snapshotText(snapshot: Record<string, unknown>): string {
  if (typeof snapshot.text_excerpt === 'string') return snapshot.text_excerpt
  if (snapshot.raw_value !== undefined) {
    return `${String(snapshot.row_key ?? '')} · ${String(snapshot.column ?? '')}: ${String(snapshot.raw_value)}`
  }
  return JSON.stringify(snapshot, null, 2)
}

export function TemporalEvidenceDrawer({
  authority,
  onClose,
}: {
  authority: TemporalAuthorityReference | null
  onClose: () => void
}) {
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [item, setItem] = useState<ComparisonItem | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!authority) return
    setLoading(true)
    setError(null)
    Promise.all([getComparison(authority.comparison_id), getComparisonItems(authority.comparison_id)])
      .then(([nextComparison, items]) => {
        const resolved = items.find((candidate) => candidate.id === authority.comparison_item_id)
        if (!resolved) throw new Error('Referenced comparison item is unavailable')
        setComparison(nextComparison)
        setItem(resolved)
      })
      .catch(() => {
        setComparison(null)
        setItem(null)
        setError('Evidence unavailable')
      })
      .finally(() => setLoading(false))
  }, [authority])

  if (!authority) return null
  const evidence = item?.evidence.filter((value) => authority.evidence_ids.includes(value.id)) ?? []

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/75 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Temporal evidence">
      <button className="flex-1 cursor-default" aria-label="Close evidence" onClick={onClose} />
      <aside className="h-full w-full max-w-xl overflow-y-auto border-l border-slate-700 bg-slate-950 p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">Deterministic provenance</p>
            <h3 className="mt-2 text-xl font-semibold text-white">M4 evidence authority</h3>
          </div>
          <button className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm text-slate-300" onClick={onClose}>Close</button>
        </div>
        <dl className="mt-6 grid gap-3 text-xs text-slate-400">
          <div><dt className="text-slate-500">Comparison</dt><dd className="mt-1 break-all text-slate-200">{authority.comparison_id}</dd></div>
          <div><dt className="text-slate-500">Comparison item</dt><dd className="mt-1 break-all text-slate-200">{authority.comparison_item_id}</dd></div>
          {comparison && <div><dt className="text-slate-500">Documents</dt><dd className="mt-1 break-all text-slate-200">{comparison.source_document_id} → {comparison.target_document_id}</dd></div>}
        </dl>
        {loading && <p className="mt-8 text-sm text-slate-400">Loading evidence…</p>}
        {error && <p className="mt-8 rounded-lg border border-amber-800 bg-amber-950/30 p-3 text-sm text-amber-200">{error}</p>}
        {item && (
          <div className="mt-8">
            <p className="text-sm font-medium text-white">{item.item_type} · {item.change_type} · {item.alignment_method}</p>
            {evidence.length === 0 ? (
              <p className="mt-3 text-sm text-amber-200">Evidence unavailable</p>
            ) : evidence.map((value) => (
              <article className="mt-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4" key={value.id}>
                <p className="text-xs font-semibold text-cyan-300">{value.side} · pages {value.page_numbers.join(', ') || '—'}</p>
                <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-200">{snapshotText(value.snapshot)}</p>
                {value.doc_item_refs.length > 0 && <p className="mt-3 break-all text-xs text-slate-500">Source refs: {value.doc_item_refs.join(', ')}</p>}
                {Object.keys(value.locator).length > 0 && <pre className="mt-3 overflow-auto text-xs text-slate-500">{JSON.stringify(value.locator, null, 2)}</pre>}
                <p className="mt-3 break-all text-[11px] text-slate-600">{value.id}</p>
              </article>
            ))}
          </div>
        )}
      </aside>
    </div>
  )
}
