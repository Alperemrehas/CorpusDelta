import { useEffect, useMemo, useState } from 'react'
import {
  createComparison,
  getComparison,
  getComparisonItems,
  retryComparison,
  type Comparison,
  type ComparisonItem,
} from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import { AIInterpretation } from './AIInterpretation'

function snapshotText(snapshot: Record<string, unknown>): string {
  if (typeof snapshot.text_excerpt === 'string') return snapshot.text_excerpt
  if (snapshot.raw_value !== undefined) {
    return `${String(snapshot.row_key ?? '')} · ${String(snapshot.column ?? '')}: ${String(snapshot.raw_value)}`
  }
  return JSON.stringify(snapshot)
}

export function TemporalComparison({ documents }: { documents: DocumentSummary[] }) {
  const ready = documents.filter((document) => document.status === 'READY')
  const [documentA, setDocumentA] = useState('')
  const [documentB, setDocumentB] = useState('')
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [items, setItems] = useState<ComparisonItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const selectedA = ready.find((document) => document.id === documentA)
  const selectedB = ready.find((document) => document.id === documentB)
  const eligibility = useMemo(() => {
    if (!selectedA || !selectedB) return 'Select two READY reports.'
    if (selectedA.id === selectedB.id) return 'Select two different reports.'
    if (selectedA.family_key !== selectedB.family_key) return 'Cross-family comparison arrives in Milestone 5.'
    if (selectedA.year === selectedB.year) return 'Temporal comparison requires different years.'
    const [older, newer] = [selectedA, selectedB].sort((left, right) => left.year - right.year)
    return `Eligible: ${older.year} → ${newer.year}`
  }, [selectedA, selectedB])
  const eligible = eligibility.startsWith('Eligible:')

  useEffect(() => {
    if (!comparison || !['PENDING', 'PROCESSING'].includes(comparison.status)) return
    const timer = window.setInterval(() => {
      void getComparison(comparison.id).then(async (next) => {
        setComparison(next)
        if (next.status === 'READY') setItems(await getComparisonItems(next.id))
      })
    }, 2500)
    return () => window.clearInterval(timer)
  }, [comparison])

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!eligible) return
    setSubmitting(true)
    setError(null)
    setItems([])
    try {
      const result = await createComparison(documentA, documentB)
      setComparison(result)
      if (result.status === 'READY') setItems(await getComparisonItems(result.id))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Comparison failed')
    } finally {
      setSubmitting(false)
    }
  }

  async function retry() {
    if (!comparison) return
    setComparison(await retryComparison(comparison.id))
  }

  return (
    <section className="rounded-2xl border border-slate-700 bg-slate-900/70 p-6 lg:col-span-2">
      <h2 className="text-xl font-semibold text-white">Temporal comparison</h2>
      <p className="mt-2 text-sm text-slate-400">Deterministic same-family evidence comparison with a separately validated, evidence-grounded AI interpretation.</p>
      <form className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto]" onSubmit={(event) => void submit(event)}>
        <select className="field" value={documentA} onChange={(event) => setDocumentA(event.target.value)}>
          <option value="">Document A</option>
          {ready.map((document) => <option key={document.id} value={document.id}>{document.title} · {document.year}</option>)}
        </select>
        <select className="field" value={documentB} onChange={(event) => setDocumentB(event.target.value)}>
          <option value="">Document B</option>
          {ready.map((document) => <option key={document.id} value={document.id}>{document.title} · {document.year}</option>)}
        </select>
        <button className="rounded-lg bg-cyan-300 px-5 py-2 font-medium text-slate-950 disabled:opacity-40" disabled={!eligible || submitting}>
          {submitting ? 'Starting…' : 'Compare'}
        </button>
      </form>
      <p className={`mt-3 text-sm ${eligible ? 'text-emerald-300' : 'text-slate-400'}`}>{eligibility}</p>
      {error && <p className="mt-3 text-sm text-rose-200">{error}</p>}
      {comparison && (
        <div className="mt-5 rounded-xl border border-slate-700 bg-slate-950/50 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="font-medium text-white">{comparison.status}{comparison.processing_phase ? ` · ${comparison.processing_phase}` : ''}</p>
            {comparison.status === 'FAILED' && <button className="text-sm text-cyan-300" onClick={() => void retry()}>Retry</button>}
          </div>
          {!comparison.semantic_fallback_available && <p className="mt-2 text-xs text-amber-200">Semantic fallback unavailable; deterministic results remain valid.</p>}
          {comparison.error_message && <p className="mt-2 text-sm text-rose-200">{comparison.error_message}</p>}
          {comparison.status === 'READY' && <pre className="mt-3 overflow-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-300">{JSON.stringify(comparison.summary, null, 2)}</pre>}
        </div>
      )}
      {comparison?.status === 'READY' && <AIInterpretation comparison={comparison} documents={documents} />}
      <div className="mt-5 grid gap-3">
        {items.map((item) => (
          <details className="rounded-xl border border-slate-700 bg-slate-950/50 p-4" key={item.id}>
            <summary className="cursor-pointer text-sm text-white">
              {item.item_type} · {item.change_type} · {item.alignment_method}
              {item.alignment_score !== null ? ` (${item.alignment_score.toFixed(3)})` : ''}
            </summary>
            <pre className="mt-3 overflow-auto text-xs text-slate-400">{JSON.stringify(item.result, null, 2)}</pre>
            {item.evidence.map((evidence) => (
              <div className="mt-3 border-l-2 border-cyan-700 pl-3 text-xs text-slate-300" key={evidence.id}>
                <p>{evidence.side} · pages {evidence.page_numbers.join(', ') || '—'}</p>
                <p className="mt-1 whitespace-pre-wrap">{snapshotText(evidence.snapshot)}</p>
              </div>
            ))}
          </details>
        ))}
      </div>
    </section>
  )
}
