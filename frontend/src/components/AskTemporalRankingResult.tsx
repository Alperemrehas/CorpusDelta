import { useMemo, useState } from 'react'
import type { AskCitation, AskMultiEditionChangeRankingAnalysis, AskMultiEditionNumericAnalysis } from '../api/ask'
import { AskTemporalAnalyticalResult } from './AskTemporalAnalyticalResult'

const PAGE_SIZE = 25

function readable(value: string): string {
  return value.replaceAll('_', ' ').toLowerCase().replace(/^./, (character) => character.toUpperCase())
}

export function AskTemporalRankingResult({ analysis, sources }: { analysis: AskMultiEditionChangeRankingAnalysis; sources: AskCitation[] }) {
  const [page, setPage] = useState(0)
  const [selectedSeriesId, setSelectedSeriesId] = useState<string | null>(null)
  const pageCount = Math.max(1, Math.ceil(analysis.matches.length / PAGE_SIZE))
  const visible = useMemo(() => analysis.matches.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE), [analysis.matches, page])
  const selected = analysis.matches.find((match) => match.segment.series_id === selectedSeriesId) ?? null
  const selectedAnalysis: AskMultiEditionNumericAnalysis | null = selected ? {
    kind: 'MULTI_EDITION_NUMERIC_ANALYSIS', family_key: analysis.family_key,
    entity_label: selected.entity_label, metric_label: selected.metric_label,
    temporal_plan_version: analysis.temporal_plan_version, temporal_plan_fingerprint: analysis.temporal_plan_fingerprint,
    temporal_lineage_version: analysis.temporal_lineage_version, temporal_lineage_fingerprint: analysis.temporal_lineage_fingerprint,
    deterministic_summary: `${selected.entity_label} · ${selected.metric_label} changed ${selected.signed_delta_display} from ${selected.first_year} to ${selected.latest_year}.`,
    citation_ids: selected.citation_ids, coverage: selected.coverage, segments: [selected.segment], boundaries: [],
  } : null

  return <div className="grid gap-6">
    <div className="rounded-2xl border border-cyan-900/70 bg-cyan-950/15 p-5"><p className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-300">Deterministic same-metric ranking</p><h3 className="mt-2 text-lg font-semibold text-white">{readable(analysis.ranking_intent)} · {analysis.metric_label}</h3><p className="mt-2 text-sm leading-6 text-slate-300">{analysis.deterministic_summary}</p><p className="mt-2 text-xs text-slate-500">{analysis.coverage.ranked_identities} complete series ranked · {analysis.coverage.returned_identities} returned · {analysis.coverage.excluded_discontinuous_or_incomplete} excluded as incomplete or discontinuous · {analysis.coverage.excluded_invalid_numeric} excluded for non-comparable numeric values</p></div>
    <div><div className="flex flex-wrap items-end justify-between gap-3"><div><h3 className="font-semibold text-white">Ranked series</h3><p className="mt-1 text-xs text-slate-500">Select one row to inspect its authoritative segment, chart, exact values, and sources.</p></div>{pageCount > 1 && <div className="flex items-center gap-2 text-xs text-slate-400"><button className="rounded border border-slate-700 px-2 py-1 disabled:opacity-40" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>Previous</button><span>{page + 1} / {pageCount}</span><button className="rounded border border-slate-700 px-2 py-1 disabled:opacity-40" disabled={page + 1 >= pageCount} onClick={() => setPage((value) => value + 1)}>Next</button></div>}</div>
      <div className="mt-3 overflow-x-auto rounded-xl border border-slate-800"><table className="min-w-full text-left text-sm"><thead className="bg-slate-950/75 text-xs uppercase tracking-wide text-slate-400"><tr><th className="px-4 py-3">Rank</th><th className="px-4 py-3">Entity</th><th className="px-4 py-3">Metric</th><th className="px-4 py-3">First</th><th className="px-4 py-3">Latest</th><th className="px-4 py-3">Change</th><th className="px-4 py-3">Trend</th><th className="px-4 py-3">Evidence</th></tr></thead><tbody className="divide-y divide-slate-800/70">{visible.map((match) => <tr className="cursor-pointer hover:bg-slate-800/35" key={match.segment.series_id} onClick={() => setSelectedSeriesId(match.segment.series_id)}><td className="px-4 py-3 font-mono text-slate-400">{match.rank}</td><td className="px-4 py-3 font-medium text-white">{match.entity_label}</td><td className="px-4 py-3 text-slate-300">{match.metric_label}</td><td className="px-4 py-3 font-mono text-slate-300">{match.first_year}: {match.first_value}</td><td className="px-4 py-3 font-mono text-slate-300">{match.latest_year}: {match.latest_value}</td><td className="px-4 py-3 font-mono text-cyan-300">{match.signed_delta_display}</td><td className="px-4 py-3 text-cyan-300">{readable(match.trend)}</td><td className="px-4 py-3 text-slate-400">{match.citation_ids.length ? `${match.citation_ids.length} source${match.citation_ids.length === 1 ? '' : 's'}` : 'Evidence unavailable'}</td></tr>)}</tbody></table></div></div>
    {selectedAnalysis && <div className="rounded-2xl border border-slate-800 bg-slate-950/20 p-5"><AskTemporalAnalyticalResult analysis={selectedAnalysis} sources={sources} /></div>}
  </div>
}
