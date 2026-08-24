import { useEffect, useMemo, useState } from 'react'
import type { AskCitation, AskMetricCell, AskNumericTableAnalysis } from '../api/ask'

const PAGE_SIZE = 25

const unavailableLabels: Record<string, string> = {
  NO_M4_NUMERIC_ITEM: 'No authoritative change item',
  BLANK_SOURCE: 'Source value is blank',
  BLANK_TARGET: 'Target value is blank',
  MISSING_ROW: 'Row is missing in one edition',
  METRIC_NOT_AVAILABLE: 'Metric is not available',
}

function numericValue(value: string | null): number | null {
  if (value === null) return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function displayValue(raw: unknown, parsed: string | null): string {
  if (raw === null || raw === undefined || raw === '') return parsed ?? '—'
  return typeof raw === 'string' ? raw : String(raw)
}

function AnalyticalChart({
  rows,
  metric,
  sourceYear,
  targetYear,
}: {
  rows: { display_label: string; metrics: AskMetricCell[] }[]
  metric: string
  sourceYear: number
  targetYear: number
}) {
  const values = rows
    .map((row) => ({
      label: row.display_label,
      cell: row.metrics.find((cell) => cell.metric === metric),
    }))
    .filter(
      (entry): entry is { label: string; cell: AskMetricCell } =>
        entry.cell?.state === 'AUTHORITATIVE_CHANGE' &&
        numericValue(entry.cell.source_value) !== null &&
        numericValue(entry.cell.target_value) !== null,
    )
    .slice(0, 12)
  if (!values.length) {
    return <p className="text-sm text-slate-400">No authoritative numeric cells are available to chart.</p>
  }
  const maximum = Math.max(
    1,
    ...values.flatMap(({ cell }) => [
      Math.abs(numericValue(cell.source_value) ?? 0),
      Math.abs(numericValue(cell.target_value) ?? 0),
    ]),
  )
  const rowHeight = 46
  const width = 760
  const labelWidth = 150
  const plotWidth = width - labelWidth - 20
  return (
    <div className="overflow-x-auto">
      <svg
        aria-label={`${metric} source and target values`}
        className="min-w-[700px]"
        role="img"
        viewBox={`0 0 ${width} ${values.length * rowHeight + 42}`}
      >
        <text fill="#94a3b8" fontSize="11" x={labelWidth} y="14">
          {sourceYear}
        </text>
        <text fill="#94a3b8" fontSize="11" x={labelWidth + 70} y="14">
          {targetYear}
        </text>
        {values.map(({ label, cell }, index) => {
          const y = index * rowHeight + 28
          const source = Math.abs(numericValue(cell.source_value) ?? 0)
          const target = Math.abs(numericValue(cell.target_value) ?? 0)
          return (
            <g key={cell.fact_id}>
              <text fill="#cbd5e1" fontSize="11" x="0" y={y + 14}>
                {label.length > 22 ? `${label.slice(0, 21)}…` : label}
              </text>
              <rect fill="#64748b" height="11" rx="3" width={(source / maximum) * plotWidth} x={labelWidth} y={y} />
              <rect fill="#22d3ee" height="11" rx="3" width={(target / maximum) * plotWidth} x={labelWidth} y={y + 15} />
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function AskAnalyticalResult({
  analysis,
  sources,
}: {
  analysis: AskNumericTableAnalysis
  sources: AskCitation[]
}) {
  const initialTable = Math.max(
    0,
    analysis.tables.findIndex((table) => table.table_item_id === analysis.selected_table_item_id),
  )
  const [tableIndex, setTableIndex] = useState(initialTable)
  const [page, setPage] = useState(0)
  const [showAllChanges, setShowAllChanges] = useState(false)
  const table = analysis.tables[tableIndex]
  const [metric, setMetric] = useState(table?.available_metrics[0] ?? table?.requested_metrics[0] ?? '')
  useEffect(() => {
    setPage(0)
    setMetric(table?.available_metrics[0] ?? table?.requested_metrics[0] ?? '')
  }, [table])
  const pageCount = Math.max(1, Math.ceil((table?.rows.length ?? 0) / PAGE_SIZE))
  const rows = useMemo(
    () => table?.rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [],
    [page, table],
  )
  const primarySources = useMemo(
    () => sources.filter((source) => table?.citation_ids.includes(source.citation_id)),
    [sources, table],
  )
  const visibleChanges = showAllChanges ? table?.key_changes : table?.key_changes.slice(0, 6)
  if (!table) return null
  return (
    <div className="grid gap-6">
      <div className="rounded-2xl border border-cyan-900/70 bg-cyan-950/15 p-5">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-300">Deterministic analysis</p>
        <h3 className="mt-2 text-lg font-semibold text-white">
          {analysis.source_year} → {analysis.target_year} structured comparison
        </h3>
        <p className="mt-2 text-sm leading-6 text-slate-300">
          {table.deterministic_summary}
        </p>
        {analysis.tables.length > 1 && (
          <select className="field mt-4 max-w-md" value={tableIndex} onChange={(event) => setTableIndex(Number(event.target.value))}>
            {analysis.tables.map((item, index) => <option key={item.table_item_id} value={index}>Table {index + 1} · {item.dimension_labels.join(' / ')}</option>)}
          </select>
        )}
      </div>

      <div>
        <h3 className="font-semibold text-white">Key changes</h3>
        {table.key_changes.length ? (
          <div className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {visibleChanges?.map((change) => (
              <article className="rounded-xl border border-slate-800 bg-slate-950/45 p-4" key={change.fact_id}>
                <p className="text-xs uppercase tracking-wide text-cyan-300">{change.metric}</p>
                <p className="mt-2 font-medium text-white">{change.display_label}</p>
                <p className="mt-2 text-lg font-semibold text-slate-100">{change.source_value} → {change.target_value}</p>
                <p className="mt-1 text-sm font-medium text-cyan-200">
                  {change.absolute_delta_display}
                  {change.relative_percentage_change_display ? ` · ${change.relative_percentage_change_display}` : ''}
                  {change.percentage_point_delta_display ? ` · ${change.percentage_point_delta_display}` : ''}
                </p>
                <p className="mt-1 text-xs text-slate-500">Largest authoritative {change.direction === 'INCREASED' ? 'increase' : 'decrease'} within this metric</p>
              </article>
            ))}
          </div>
        ) : <p className="mt-2 text-sm text-slate-400">No authoritative numeric changes were available.</p>}
        {table.key_changes.length > 6 && <button className="mt-3 text-sm text-cyan-300" onClick={() => setShowAllChanges((value) => !value)}>{showAllChanges ? 'Show fewer' : `Show all ${table.key_changes.length} changes`}</button>}
      </div>

      <div>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><h3 className="font-semibold text-white">Comparison table</h3><p className="mt-1 text-xs text-slate-500">{table.coverage.total_rows} rows are in scope · {table.coverage.matched_rows} match the requested conditions · authoritative comparisons are shown where available{table.coverage.truncated ? ` · ${table.coverage.omitted_rows} matched rows omitted by response limit` : ''}</p></div>
          <p className="text-xs text-slate-400">Available: {table.available_metrics.join(', ') || 'none'} · Unavailable: {table.unavailable_metrics.join(', ') || 'none'}</p>
        </div>
        <div className="mt-3 overflow-x-auto rounded-xl border border-slate-800">
          <table className="min-w-full divide-y divide-slate-800 text-left text-sm">
            <thead className="bg-slate-950/75 text-xs uppercase tracking-wide text-slate-400"><tr><th className="px-4 py-3">{table.dimension_labels.join(' / ')}</th><th className="px-4 py-3">Metric</th><th className="px-4 py-3">{analysis.source_year}</th><th className="px-4 py-3">{analysis.target_year}</th><th className="px-4 py-3">Change</th></tr></thead>
            <tbody className="divide-y divide-slate-800/70">
              {rows.flatMap((row) => row.metrics.map((cell, metricIndex) => (
                <tr key={cell.fact_id}>
                  <td className="px-4 py-3 font-medium text-white">{metricIndex === 0 ? row.display_label : ''}</td>
                  <td className="px-4 py-3 text-slate-300">{cell.metric}</td>
                  {cell.state === 'AUTHORITATIVE_CHANGE' ? <><td className="px-4 py-3 text-slate-200">{displayValue(cell.source_raw, cell.source_value)}</td><td className="px-4 py-3 text-slate-200">{displayValue(cell.target_raw, cell.target_value)}</td><td className="px-4 py-3"><span className="font-medium text-cyan-200">{cell.absolute_delta_display}</span>{cell.relative_percentage_change_display && <span className="ml-2 text-xs text-slate-400">{cell.relative_percentage_change_display}</span>}{cell.percentage_point_delta_display && <span className="ml-2 text-xs text-slate-400">{cell.percentage_point_delta_display}</span>}</td></> : <td className="px-4 py-3 text-slate-500" colSpan={3}>{unavailableLabels[cell.state] ?? cell.state.replaceAll('_', ' ')}</td>}
                </tr>
              )))}
            </tbody>
          </table>
        </div>
        {pageCount > 1 && <div className="mt-3 flex items-center justify-end gap-3"><button className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm disabled:opacity-40" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>Previous</button><span className="text-xs text-slate-400">Page {page + 1} of {pageCount}</span><button className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm disabled:opacity-40" disabled={page + 1 >= pageCount} onClick={() => setPage((value) => value + 1)}>Next</button></div>}
      </div>

      <div>
        <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold text-white">Authoritative values</h3><select className="field max-w-xs" value={metric} onChange={(event) => setMetric(event.target.value)}>{table.available_metrics.map((value) => <option key={value} value={value}>{value}</option>)}</select></div>
        <div className="mt-3 rounded-xl border border-slate-800 bg-slate-950/45 p-4"><AnalyticalChart metric={metric} rows={table.rows} sourceYear={analysis.source_year} targetYear={analysis.target_year} /></div>
      </div>

      {primarySources.length > 0 && <div>
        <h3 className="font-semibold text-white">Sources</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {primarySources.map((source) => {
            const cell = table.rows.flatMap((row) => row.metrics.map((metricCell) => ({ row, metricCell }))).find(({ metricCell }) => metricCell.evidence.some((evidence) => evidence.evidence_id === source.evidence_id))
            const side = String(source.structured_data?.side ?? '')
            const value = side === 'SOURCE' ? cell?.metricCell.source_raw : cell?.metricCell.target_raw
            return <article className="rounded-xl border border-slate-800 bg-slate-950/45 p-4" key={source.citation_id}>
              <p className="font-medium text-white">{cell ? `${cell.row.display_label} · ${cell.metricCell.metric}` : source.document_title}</p>
              <p className="mt-1 text-xs text-cyan-300">{source.year}{source.page_numbers.length ? ` · p. ${source.page_numbers.join(', ')}` : ''}{value !== null && value !== undefined && value !== '' ? ` · ${String(value)}` : ''}</p>
              <p className="mt-3 line-clamp-3 text-sm leading-6 text-slate-300">{source.excerpt}</p>
            </article>
          })}
        </div>
      </div>}
    </div>
  )
}
