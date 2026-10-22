import { useMemo, useState } from 'react'
import type { AskMultiEditionNumericAnalysis, AskMultiEditionPatternAnalysis } from '../api/ask'
import { AskTemporalAnalyticalResult } from './AskTemporalAnalyticalResult'
import { Button } from './ui/Button'
import { RefMarks } from './ui/EvidenceReference'
import { Pagination, TableFrame, td, tdMuted, th, tr } from './ui/Table'
import { readable } from './ui/tone'

const PAGE_SIZE = 25

export function AskTemporalPatternResult({ analysis, numbers, scope = 'evidence' }: { analysis: AskMultiEditionPatternAnalysis; numbers: Map<string, number>; scope?: string }) {
  const [page, setPage] = useState(0)
  const [selectedSeriesId, setSelectedSeriesId] = useState<string | null>(null)
  const pageCount = Math.max(1, Math.ceil(analysis.matches.length / PAGE_SIZE))
  const visible = useMemo(() => analysis.matches.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE), [analysis.matches, page])
  const selected = analysis.matches.find((match) => match.segment.series_id === selectedSeriesId) ?? null
  const selectedAnalysis: AskMultiEditionNumericAnalysis | null = selected
    ? {
        kind: 'MULTI_EDITION_NUMERIC_ANALYSIS',
        family_key: analysis.family_key,
        entity_label: selected.entity_label,
        metric_label: selected.metric_label,
        temporal_plan_version: analysis.temporal_plan_version,
        temporal_plan_fingerprint: analysis.temporal_plan_fingerprint,
        temporal_lineage_version: analysis.temporal_lineage_version,
        temporal_lineage_fingerprint: analysis.temporal_lineage_fingerprint,
        deterministic_summary: `${selected.entity_label}, ${selected.metric_label}: an authoritative ${selected.trend.toLowerCase()} trend across every scoped edition.`,
        citation_ids: selected.citation_ids,
        coverage: selected.coverage,
        segments: [selected.segment],
        boundaries: [],
      }
    : null
  const coverage = analysis.coverage

  return (
    <div className="grid gap-8 [&>*]:min-w-0">
      <div>
        <h3 className="text-base font-semibold">{readable(analysis.requested_pattern)}</h3>
        <p className="measure mt-1 text-sm">{analysis.deterministic_summary}</p>
        <p className="mt-1 text-xs text-muted">
          {coverage.matched_identities} full-population matches, {coverage.returned_identities} returned, {coverage.excluded_discontinuous_or_incomplete} incomplete or discontinuous series excluded.
        </p>
      </div>

      <div>
        <TableFrame standalone caption="Matching series" description="Select a series to inspect its segment, chart, exact values, and evidence.">
          <thead>
            <tr>
              <th className={th} scope="col">Series</th>
              <th className={th} scope="col">Metric</th>
              <th className={th} scope="col">Trend</th>
              <th className={th} scope="col">Edition values</th>
              <th className={th} scope="col">Evidence</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((match) => {
              const isSelected = match.segment.series_id === selectedSeriesId
              return (
                <tr className={`${tr} ${isSelected ? 'bg-accent-tint/40' : ''}`} key={match.segment.series_id}>
                  <td className={`${td} min-w-40`}>
                    <button
                      aria-controls="selected-series"
                      aria-expanded={isSelected}
                      className={`text-left underline-offset-2 hover:underline ${isSelected ? 'font-medium text-graphite' : 'text-accent'}`}
                      onClick={() => setSelectedSeriesId(isSelected ? null : match.segment.series_id)}
                      type="button"
                    >
                      {match.entity_label}
                    </button>
                  </td>
                  <td className={tdMuted}>{match.metric_label}</td>
                  <td className={td}>{readable(match.trend)}</td>
                  <td className={`${td} font-mono text-xs tabular-nums`}>
                    {match.segment.points.map((point) => (
                      <span className="mr-3 inline-block whitespace-nowrap" key={point.year}>
                        <span className="text-muted">{point.year}</span> {String(point.raw_value ?? point.value)}
                      </span>
                    ))}
                  </td>
                  <td className={td}>
                    {match.citation_ids.length ? <RefMarks ids={match.citation_ids} numbers={numbers} scope={scope} /> : <span className="text-xs text-muted">Unavailable</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </TableFrame>
        <Pagination className="mt-3" label="Matching series pages" onPage={setPage} page={page} pageCount={pageCount} />
      </div>

      {selectedAnalysis && (
        <div className="rounded-surface border border-border bg-surface-2 p-5" id="selected-series">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <p className="text-xs text-muted">Selected series</p>
            <Button onClick={() => setSelectedSeriesId(null)} size="sm" variant="quiet">
              Clear selection
            </Button>
          </div>
          <div className="mt-2">
            <AskTemporalAnalyticalResult analysis={selectedAnalysis} numbers={numbers} scope={scope} />
          </div>
        </div>
      )}
    </div>
  )
}
