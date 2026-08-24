import { useEffect, useMemo, useState } from 'react'
import { getComparisonItems, type ComparisonItem } from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import {
  getFamilyTemporalAnalysis,
  type FamilyTemporalAnalysis,
  type NumericTemporalSeries,
  type PairState,
  type TemporalAuthorityReference,
} from '../api/temporal'
import { PairInterpretationStatus } from './PairInterpretationStatus'
import { TemporalEvidenceDrawer } from './TemporalEvidenceDrawer'

function readable(value: string): string {
  return value.toLowerCase().replaceAll('_', ' ').replace(/^./, (letter) => letter.toUpperCase())
}

function stateClasses(state: PairState): string {
  if (state === 'READY') return 'border-emerald-700 bg-emerald-950/60 text-emerald-200'
  if (state === 'MISSING') return 'border-amber-700 bg-amber-950/60 text-amber-200'
  return 'border-rose-700 bg-rose-950/50 text-rose-200'
}

function eventClasses(event: string): string {
  if (event === 'MODIFIED_ACROSS_EDITIONS') return 'border-cyan-800 bg-cyan-950/50 text-cyan-200'
  if (event === 'ADDED') return 'border-emerald-800 bg-emerald-950/50 text-emerald-200'
  if (event === 'REMOVED' || event === 'LINEAGE_BREAK') return 'border-rose-800 bg-rose-950/40 text-rose-200'
  return 'border-slate-700 bg-slate-900 text-slate-300'
}

function Fingerprint({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <p className="text-[11px] uppercase tracking-[0.14em] text-slate-500">{label}</p>
      <p className="mt-1 truncate font-mono text-xs text-slate-300" title={value}>{value}</p>
    </div>
  )
}

function NumericChart({ series }: { series: NumericTemporalSeries }) {
  const plotted = series.points.map((point) => ({ ...point, numeric: Number(point.value) }))
  const valid = plotted.every((point) => Number.isFinite(point.numeric))
  if (!valid || plotted.length === 0) return <p className="text-sm text-slate-400">This authoritative series cannot be plotted numerically.</p>
  const width = 680
  const height = 220
  const paddingX = 54
  const paddingY = 30
  const values = plotted.map((point) => point.numeric)
  const minimum = Math.min(...values)
  const maximum = Math.max(...values)
  const range = maximum - minimum || 1
  const coordinates = plotted.map((point, index) => ({
    ...point,
    x: plotted.length === 1 ? width / 2 : paddingX + (index * (width - paddingX * 2)) / (plotted.length - 1),
    y: paddingY + ((maximum - point.numeric) * (height - paddingY * 2)) / range,
  }))

  return (
    <div className="overflow-x-auto">
      <svg className="min-w-[620px]" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${series.normalized_row_key} ${series.normalized_column} ${series.trend.toLowerCase()} trend`}>
        <line x1={paddingX} x2={width - paddingX} y1={height - paddingY} y2={height - paddingY} stroke="#334155" />
        {coordinates.length > 1 && <polyline fill="none" stroke="#67e8f9" strokeWidth="3" points={coordinates.map((point) => `${point.x},${point.y}`).join(' ')} />}
        {coordinates.map((point) => (
          <g key={`${point.year}-${point.table_id}`}>
            <circle cx={point.x} cy={point.y} r="6" fill="#67e8f9" stroke="#083344" strokeWidth="3" />
            <text x={point.x} y={point.y - 14} textAnchor="middle" fill="#e2e8f0" fontSize="13">{point.value}{point.kind === 'PERCENT' ? '%' : ''}</text>
            <text x={point.x} y={height - 8} textAnchor="middle" fill="#94a3b8" fontSize="12">{point.year}</text>
          </g>
        ))}
      </svg>
    </div>
  )
}

type LineageFilter = 'ALL' | 'MODIFIED_ACROSS_EDITIONS' | 'CONTINUED' | 'ADDED' | 'REMOVED' | 'REVIEW'

function itemLabel(item: ComparisonItem | undefined, kind: string): string {
  if (!item) return `${readable(kind)} lineage`
  const result = item.result
  for (const key of ['target_heading', 'source_heading', 'heading', 'target_caption', 'source_caption', 'caption', 'title']) {
    if (typeof result[key] === 'string' && result[key]) return result[key]
  }
  for (const evidence of item.evidence) {
    for (const key of ['heading', 'caption', 'section_path']) {
      if (typeof evidence.snapshot[key] === 'string' && evidence.snapshot[key]) return String(evidence.snapshot[key])
    }
  }
  return `${readable(kind)} lineage`
}

export function FamilyEvolution({ documents, initialFamily, onFamilyChange }: { documents: DocumentSummary[]; initialFamily?: string; onFamilyChange?: (family: string) => void }) {
  const families = useMemo(() => Array.from(new Set(documents.filter((document) => document.status === 'READY').map((document) => document.family_key))).sort((left, right) => {
    if (left === 'cwix_recommendations') return -1
    if (right === 'cwix_recommendations') return 1
    return left.localeCompare(right)
  }), [documents])
  const [family, setFamily] = useState(initialFamily ?? '')
  const [analysis, setAnalysis] = useState<FamilyTemporalAnalysis | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [seriesId, setSeriesId] = useState('')
  const [authority, setAuthority] = useState<TemporalAuthorityReference | null>(null)
  const [filter, setFilter] = useState<LineageFilter>('ALL')
  const [itemLookup, setItemLookup] = useState<Record<string, ComparisonItem>>({})
  const [visibleGroups, setVisibleGroups] = useState(8)

  useEffect(() => {
    if (!families.length) {
      setFamily('')
      return
    }
    if (!family || !families.includes(family)) {
      const fallback = families[0]
      setFamily(fallback)
      if (!initialFamily) onFamilyChange?.(fallback)
    }
  }, [families, family, initialFamily, onFamilyChange])

  useEffect(() => {
    if (initialFamily && families.includes(initialFamily)) setFamily(initialFamily)
  }, [initialFamily, families])

  useEffect(() => {
    if (!family) {
      setAnalysis(null)
      return
    }
    setLoading(true)
    setError(null)
    let active = true
    void getFamilyTemporalAnalysis(family)
      .then((result) => {
        if (!active) return
        setAnalysis(result)
        setSeriesId(result.lineage.numeric_series[0]?.series_id ?? '')
        const ids = result.timeline.pairs.filter((pair) => pair.comparison_state === 'READY' && pair.comparison_id).map((pair) => pair.comparison_id!)
        void Promise.all(ids.map((id) => getComparisonItems(id))).then((lists) => {
          if (active) setItemLookup(Object.fromEntries(lists.flat().map((item) => [item.id, item])))
        }).catch(() => { if (active) setItemLookup({}) })
      })
      .catch((reason) => {
        if (!active) return
        setAnalysis(null)
        setError(reason instanceof Error ? reason.message : 'Temporal analysis is unavailable')
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [family])

  const selectedSeries = analysis?.lineage.numeric_series.find((series) => series.series_id === seriesId) ?? analysis?.lineage.numeric_series[0]
  const modifications = analysis?.lineage.structural_lineages.reduce((count, lineage) => count + lineage.events.filter((event) => event.event_type === 'MODIFIED_ACROSS_EDITIONS').length, 0) ?? 0
  const cards = analysis ? [
    ['Editions', analysis.timeline.editions.length],
    ['Structural lineages', analysis.lineage.structural_lineages.length],
    ['Numeric series', analysis.lineage.numeric_series.length],
    ['Modifications', modifications],
    ['Breaks', analysis.lineage.breaks.length],
  ] : []
  const filteredLineages = analysis?.lineage.structural_lineages.filter((lineage) => {
    if (filter === 'ALL') return true
    if (filter === 'REVIEW') return lineage.events.some((event) => event.event_type === 'LINEAGE_BREAK')
    return lineage.events.some((event) => event.event_type === filter)
  }) ?? []
  const groupedLineages = Array.from(filteredLineages.reduce((groups, lineage) => {
    const reference = lineage.points[0]?.authority.comparison_item_id ?? lineage.events.find((event) => event.authority)?.authority?.comparison_item_id
    const label = itemLabel(reference ? itemLookup[reference] : undefined, lineage.kind)
    const values = groups.get(label) ?? []; values.push(lineage); groups.set(label, values); return groups
  }, new Map<string, typeof filteredLineages>())).sort(([left], [right]) => left.localeCompare(right))

  return (
    <section className="mt-12 rounded-3xl border border-cyan-900/60 bg-slate-900/75 p-6 shadow-2xl shadow-cyan-950/20 sm:p-8">
      <div className="flex flex-wrap items-end justify-between gap-5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-cyan-300">Cumulative corpus evolution</p>
          <h2 className="mt-2 text-3xl font-semibold tracking-tight text-white">Family evolution</h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">Deterministic structure, numeric trends, and source-traceable evidence across every available edition.</p>
        </div>
        <label className="grid min-w-64 gap-2 text-xs uppercase tracking-wide text-slate-400">
          Document family
          <select className="field normal-case tracking-normal" value={family} onChange={(event) => { const selected = event.target.value; setFamily(selected); onFamilyChange?.(selected) }}>
            {!families.length && <option value="">No READY families</option>}
            {families.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
      </div>

      {!family && <p className="mt-8 rounded-xl border border-slate-800 bg-slate-950/40 p-5 text-sm text-slate-400">Upload and process reports to begin a family timeline.</p>}
      {loading && <p className="mt-8 text-sm text-slate-400">Loading deterministic family analysis…</p>}
      {error && <p className="mt-8 rounded-xl border border-rose-800 bg-rose-950/30 p-4 text-sm text-rose-200">{error}</p>}

      {analysis && !loading && (
        <div className="mt-8 grid gap-8">
          <div className="grid gap-5 rounded-2xl border border-slate-800 bg-slate-950/45 p-5 lg:grid-cols-[1fr_1.4fr]">
            <div>
              <p className="text-sm text-slate-400">Family</p>
              <p className="mt-1 text-2xl font-semibold text-white">{analysis.family_key}</p>
              <p className="mt-2 text-sm text-emerald-300">Deterministic analysis · version {analysis.lineage.temporal_lineage_version}</p>
              <p className="mt-1 text-sm text-slate-400">{analysis.timeline.editions.length ? `${analysis.timeline.editions[0].year}–${analysis.timeline.editions.at(-1)?.year}` : 'No editions'}</p>
            </div>
            <div className="grid min-w-0 gap-4">
              <Fingerprint label="Temporal plan fingerprint" value={analysis.timeline.temporal_plan_fingerprint} />
              <Fingerprint label="Temporal lineage fingerprint" value={analysis.lineage.temporal_lineage_fingerprint} />
            </div>
          </div>

          {analysis.timeline.editions.length === 0 ? <p className="text-sm text-slate-400">This family has no READY editions.</p> : (
            <div>
              <h3 className="text-lg font-semibold text-white">Edition timeline</h3>
              <div className="mt-4 flex items-center gap-3 overflow-x-auto pb-2">
                {analysis.timeline.editions.map((edition, index) => {
                  const pair = analysis.timeline.pairs[index]
                  return (
                    <div className="contents" key={edition.document_id}>
                      <div className="min-w-28 rounded-xl border border-slate-700 bg-slate-950 px-5 py-4 text-center">
                        <p className="text-2xl font-semibold text-white">{edition.year}</p>
                        <p className="mt-1 text-[10px] uppercase tracking-wide text-slate-500">Edition</p>
                      </div>
                      {pair && (
                        <div className="flex min-w-40 items-center gap-2">
                          <span className={`h-0.5 flex-1 ${pair.comparison_state === 'READY' ? 'bg-emerald-700' : 'border-t-2 border-dashed border-amber-700'}`} />
                          <span className={`rounded-full border px-3 py-1 text-[10px] font-semibold ${stateClasses(pair.comparison_state)}`}>{pair.comparison_state}</span>
                          <span className={`h-0.5 flex-1 ${pair.comparison_state === 'READY' ? 'bg-emerald-700' : 'border-t-2 border-dashed border-amber-700'}`} />
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {cards.map(([label, value]) => <div className="rounded-xl border border-slate-800 bg-slate-950/45 p-4" key={label}><p className="text-3xl font-semibold text-white">{value}</p><p className="mt-1 text-xs text-slate-400">{label}</p></div>)}
          </div>

          <div>
            <div className="flex flex-wrap items-end justify-between gap-4"><div><h3 className="text-lg font-semibold text-white">Structural evolution</h3><p className="mt-1 text-sm text-slate-400">Grouped by the closest deterministic section or table label.</p></div><div className="flex flex-wrap gap-2">{([['ALL', 'All'], ['MODIFIED_ACROSS_EDITIONS', 'Modified'], ['CONTINUED', 'Continued'], ['ADDED', 'Added'], ['REMOVED', 'Removed'], ['REVIEW', 'Requires review']] as const).map(([value, label]) => <button className={`rounded-full border px-3 py-1 text-xs ${filter === value ? 'border-cyan-500 bg-cyan-950 text-cyan-200' : 'border-slate-700 text-slate-400'}`} key={value} onClick={() => { setFilter(value); setVisibleGroups(8) }}>{label}</button>)}</div></div>
            {analysis.lineage.structural_lineages.length === 0 ? <p className="mt-3 text-sm text-slate-400">No deterministic structural lineages are available.</p> : (
              <div className="mt-4 grid gap-3">{groupedLineages.slice(0, visibleGroups).map(([label, lineages]) => <details className="rounded-xl border border-slate-800 bg-slate-950/45 p-5" key={label}><summary className="cursor-pointer"><span className="font-medium text-white">{label}</span><span className="ml-3 text-xs text-slate-500">{lineages.length} lineage{lineages.length === 1 ? '' : 's'}</span></summary><div className="mt-4 grid gap-3 md:grid-cols-2">{lineages.map((lineage) => <article className="rounded-lg border border-slate-800 bg-slate-950 p-4" key={lineage.lineage_id}><div className="flex items-center justify-between gap-3"><span className="rounded-full border border-slate-700 px-2.5 py-1 text-xs text-slate-300">{lineage.kind}</span><span className="text-xs text-slate-500">{lineage.points.map((point) => point.year).join(' → ')}</span></div><div className="mt-3 flex flex-wrap gap-2">{lineage.events.map((event, index) => <button className={`rounded-full border px-2.5 py-1 text-[11px] ${eventClasses(event.event_type)} disabled:cursor-default`} disabled={!event.authority} key={`${event.year}-${event.event_type}-${index}`} onClick={() => event.authority && setAuthority(event.authority)}>{event.year} · {readable(event.event_type)}</button>)}</div><details className="mt-3 text-xs text-slate-500"><summary className="cursor-pointer text-slate-400">Entity progression and technical identity</summary><div className="mt-2 grid gap-2">{lineage.points.map((point) => <button className="break-all text-left hover:text-cyan-300" key={`${point.year}-${point.entity_id}`} onClick={() => setAuthority(point.authority)}>{point.year} · {point.entity_id}</button>)}<p className="break-all">Lineage · {lineage.lineage_id}</p></div></details></article>)}</div></details>)}{visibleGroups < groupedLineages.length && <button className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300" onClick={() => setVisibleGroups((value) => value + 8)}>Show more groups ({groupedLineages.length - visibleGroups} remaining)</button>}{groupedLineages.length === 0 && <p className="text-sm text-slate-400">No lineages match this filter.</p>}</div>
            )}
          </div>

          <div>
            <div className="flex flex-wrap items-end justify-between gap-4"><div><h3 className="text-lg font-semibold text-white">Numeric evolution</h3><p className="mt-1 text-sm text-slate-400">Exact deterministic measurements only; missing points are never interpolated.</p></div>{analysis.lineage.numeric_series.length > 1 && <select className="field" value={selectedSeries?.series_id ?? ''} onChange={(event) => setSeriesId(event.target.value)}>{analysis.lineage.numeric_series.map((series) => <option value={series.series_id} key={series.series_id}>{series.normalized_row_key} · {series.normalized_column}</option>)}</select>}</div>
            {!selectedSeries ? <p className="mt-4 text-sm text-slate-400">No authoritative numeric series are available.</p> : (
              <div className="mt-4 rounded-2xl border border-slate-800 bg-slate-950/45 p-5">
                <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm font-medium text-white">{selectedSeries.normalized_row_key} · {selectedSeries.normalized_column}</p><p className="mt-1 text-xs text-slate-500">{selectedSeries.points[0]?.kind ?? 'NUMBER'} authority</p></div><span className="rounded-full border border-cyan-800 bg-cyan-950/50 px-3 py-1 text-sm font-semibold text-cyan-200">{readable(selectedSeries.trend)}</span></div>
                <div className="mt-5"><NumericChart series={selectedSeries} /></div>
                <div className="mt-4 overflow-x-auto"><table className="w-full text-left text-sm"><thead className="text-xs uppercase tracking-wide text-slate-500"><tr><th className="py-2">Year</th><th className="py-2">Exact value</th><th className="py-2">Kind</th><th className="py-2 text-right">Authority</th></tr></thead><tbody>{selectedSeries.points.map((point) => <tr className="border-t border-slate-800" key={`${point.year}-${point.table_id}`}><td className="py-3 text-slate-300">{point.year}</td><td className="py-3 font-mono text-white">{point.value}{point.kind === 'PERCENT' ? '%' : ''}</td><td className="py-3 text-slate-400">{point.kind}</td><td className="py-3 text-right"><button className="text-xs text-cyan-300" onClick={() => setAuthority(point.authority)}>Evidence</button></td></tr>)}</tbody></table></div>
              </div>
            )}
          </div>

          {analysis.lineage.breaks.length > 0 && <details className="rounded-2xl border border-amber-900/70 bg-amber-950/15 p-5"><summary className="cursor-pointer text-lg font-semibold text-amber-100">{analysis.lineage.breaks.length} items require review</summary><p className="mt-2 text-sm text-slate-400">These deterministic boundaries are not treated as continuous lineage.</p><div className="mt-4 grid gap-2">{analysis.lineage.breaks.map((value, index) => <button className="rounded-xl border border-amber-800 bg-slate-950/40 p-4 text-left text-sm text-amber-100" key={`${value.source_year}-${value.target_year}-${index}`} onClick={() => value.authority && setAuthority(value.authority)}>{value.source_year} → {value.target_year} · {readable(value.reason)}</button>)}</div></details>}

          <div><h3 className="text-lg font-semibold text-white">Optional validated AI interpretation</h3><p className="mt-1 text-sm text-slate-400">Pairwise stored interpretations are supplementary and never block deterministic family evolution.</p><div className="mt-4 grid gap-3 md:grid-cols-2">{analysis.timeline.pairs.filter((pair) => pair.comparison_state === 'READY' && pair.comparison_id).map((pair) => <PairInterpretationStatus comparisonId={pair.comparison_id!} years={`${pair.source_year} → ${pair.target_year}`} key={pair.comparison_id} />)}{!analysis.timeline.pairs.some((pair) => pair.comparison_state === 'READY' && pair.comparison_id) && <p className="text-sm text-slate-400">No READY pairwise comparisons are available.</p>}</div></div>
        </div>
      )}
      <TemporalEvidenceDrawer authority={authority} onClose={() => setAuthority(null)} />
    </section>
  )
}
