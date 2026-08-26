import { useMemo } from 'react'
import type {
  AskCitation,
  AskMultiEditionNumericAnalysis,
  AskTemporalNumericSegment,
} from '../api/ask'

function readable(value: string): string {
  return value.replaceAll('_', ' ').toLowerCase().replace(/^./, (character) => character.toUpperCase())
}

function displayValue(value: unknown, fallback: string, percent: boolean): string {
  const rendered = value === null || value === undefined || value === '' ? fallback : String(value)
  return percent && !rendered.includes('%') ? `${rendered}%` : rendered
}

function SegmentChart({ segments }: { segments: AskTemporalNumericSegment[] }) {
  const points = segments.flatMap((segment) => segment.points.map((point) => ({ ...point, numeric: Number(point.value) })))
  if (!points.length || points.some((point) => !Number.isFinite(point.numeric))) {
    return <p className="text-sm text-slate-400">This authoritative series cannot be plotted numerically.</p>
  }
  const width = 720
  const height = 250
  const paddingX = 58
  const paddingY = 34
  const years = Array.from(new Set(points.map((point) => point.year))).sort((left, right) => left - right)
  const values = points.map((point) => point.numeric)
  const minimum = Math.min(...values)
  const maximum = Math.max(...values)
  const range = maximum - minimum || 1
  const x = (year: number) => years.length === 1 ? width / 2 : paddingX + (years.indexOf(year) * (width - paddingX * 2)) / (years.length - 1)
  const y = (value: number) => paddingY + ((maximum - value) * (height - paddingY * 2)) / range
  const colors = ['#67e8f9', '#a78bfa', '#fbbf24']
  return <div className="overflow-x-auto"><svg className="min-w-[660px]" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Authoritative multi-edition numeric segments">
    <line x1={paddingX} x2={width - paddingX} y1={height - paddingY} y2={height - paddingY} stroke="#334155" />
    {segments.map((segment, segmentIndex) => {
      const coordinates = segment.points.map((point) => ({ point, x: x(point.year), y: y(Number(point.value)) }))
      const color = colors[segmentIndex % colors.length]
      return <g key={segment.series_id}>
        {coordinates.length > 1 && <polyline fill="none" stroke={color} strokeWidth="3" points={coordinates.map((point) => `${point.x},${point.y}`).join(' ')} />}
        {coordinates.map(({ point, x: pointX, y: pointY }) => <g key={`${segment.series_id}-${point.year}`}>
          <circle cx={pointX} cy={pointY} r="6" fill={color} stroke="#0f172a" strokeWidth="3" />
          <text x={pointX} y={pointY - 14} textAnchor="middle" fill="#e2e8f0" fontSize="12">{displayValue(point.raw_value, point.value, point.numeric_kind === 'PERCENT')}</text>
        </g>)}
      </g>
    })}
    {years.map((year) => <text key={year} x={x(year)} y={height - 8} textAnchor="middle" fill="#94a3b8" fontSize="12">{year}</text>)}
  </svg></div>
}

export function AskTemporalAnalyticalResult({
  analysis,
  sources,
}: {
  analysis: AskMultiEditionNumericAnalysis
  sources: AskCitation[]
}) {
  const sourceLookup = useMemo(() => new Map(sources.map((source) => [source.citation_id, source])), [sources])
  const tablePoints = analysis.segments.flatMap((segment, segmentIndex) =>
    segment.points.map((point) => ({ segment, segmentIndex, point })),
  ).sort((left, right) => left.point.year - right.point.year || left.segmentIndex - right.segmentIndex)
  return <div className="grid gap-6">
    <div className="rounded-2xl border border-cyan-900/70 bg-cyan-950/15 p-5">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-300">Deterministic temporal analysis</p>
      <h3 className="mt-2 text-lg font-semibold text-white">{analysis.entity_label} · {analysis.metric_label}</h3>
      <p className="mt-2 text-sm leading-6 text-slate-300">{analysis.deterministic_summary}</p>
      <div className="mt-3 flex flex-wrap gap-2">{analysis.segments.map((segment, index) => <span className="rounded-full border border-cyan-800 bg-slate-950/50 px-3 py-1 text-xs text-cyan-200" key={segment.series_id}>Segment {index + 1} · {readable(segment.trend)}</span>)}</div>
    </div>

    <div><h3 className="font-semibold text-white">Multi-edition chart</h3><p className="mt-1 text-xs text-slate-500">Lines connect points only within an authoritative M5 segment.</p><div className="mt-3 rounded-xl border border-slate-800 bg-slate-950/45 p-4"><SegmentChart segments={analysis.segments} /></div></div>

    <div><h3 className="font-semibold text-white">Edition values</h3><p className="mt-1 text-xs text-slate-500">{analysis.coverage.editions_represented.length} of {analysis.coverage.editions_in_scope.length} editions have authoritative values · {analysis.coverage.segment_count} independent segment{analysis.coverage.segment_count === 1 ? '' : 's'}</p>
      <div className="mt-3 overflow-x-auto rounded-xl border border-slate-800"><table className="min-w-full text-left text-sm"><thead className="bg-slate-950/75 text-xs uppercase tracking-wide text-slate-400"><tr><th className="px-4 py-3">Edition</th><th className="px-4 py-3">Exact value</th><th className="px-4 py-3">Kind</th><th className="px-4 py-3">Segment / trend</th><th className="px-4 py-3">Evidence</th></tr></thead><tbody className="divide-y divide-slate-800/70">{tablePoints.map(({ segment, segmentIndex, point }) => <tr key={`${segment.series_id}-${point.year}-${point.comparison_item_id}`}><td className="px-4 py-3 text-slate-300">{point.year}</td><td className="px-4 py-3 font-mono text-white">{displayValue(point.raw_value, point.value, point.numeric_kind === 'PERCENT')}</td><td className="px-4 py-3 text-slate-400">{point.numeric_kind}</td><td className="px-4 py-3 text-slate-400">Segment {segmentIndex + 1} · {readable(segment.trend)}</td><td className="px-4 py-3 text-cyan-300">{point.citation_ids.length ? `${point.citation_ids.length} source${point.citation_ids.length === 1 ? '' : 's'}` : 'Evidence unavailable'}</td></tr>)}{analysis.coverage.missing_editions.map((year) => <tr key={`missing-${year}`}><td className="px-4 py-3 text-slate-300">{year}</td><td className="px-4 py-3 text-amber-200" colSpan={4}>No authoritative M5 numeric point</td></tr>)}</tbody></table></div>
    </div>

    {analysis.boundaries.length > 0 && <details className="rounded-xl border border-amber-900/70 bg-amber-950/15 p-4"><summary className="cursor-pointer font-medium text-amber-100">{analysis.boundaries.length} temporal boundar{analysis.boundaries.length === 1 ? 'y' : 'ies'}</summary><div className="mt-3 grid gap-2">{analysis.boundaries.map((boundary, index) => <p className="text-sm text-amber-100" key={`${boundary.source_year}-${boundary.target_year}-${index}`}>{boundary.source_year} → {boundary.target_year} · {readable(boundary.reason)}</p>)}</div></details>}

    <div><h3 className="font-semibold text-white">Sources</h3><div className="mt-3 grid gap-3 sm:grid-cols-2">{analysis.segments.flatMap((segment) => segment.points.flatMap((point) => point.citation_ids.map((citationId) => ({ point, source: sourceLookup.get(citationId) })))).filter((value): value is { point: AskTemporalNumericSegment['points'][number]; source: AskCitation } => Boolean(value.source)).map(({ point, source }) => <article className="rounded-xl border border-slate-800 bg-slate-950/45 p-4" key={source.citation_id}><p className="font-medium text-white">{point.year} · {analysis.entity_label} · {analysis.metric_label}</p><p className="mt-1 text-xs text-cyan-300">{source.page_numbers.length ? `p. ${source.page_numbers.join(', ')}` : 'Page unavailable'} · {displayValue(point.raw_value, point.value, point.numeric_kind === 'PERCENT')}</p><p className="mt-3 line-clamp-3 text-sm leading-6 text-slate-300">{source.excerpt}</p></article>)}</div></div>
  </div>
}
