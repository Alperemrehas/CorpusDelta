import { Fragment, useEffect, useMemo, useState } from 'react'
import type { AskCitation, AskMetricCell, AskNumericTableAnalysis } from '../api/ask'
import { chartColors, formatTick, niceTicks, truncateLabel } from './charts'
import { Button } from './ui/Button'
import { RefMarks } from './ui/EvidenceReference'
import { StateMessage } from './ui/StateMessage'
import { Pagination, TableFrame, td, tdMuted, tdNum, th, thNum, tr } from './ui/Table'
import { useMeasuredWidth } from './ui/useMeasuredWidth'

const PAGE_SIZE = 25
const KEY_CHANGE_PREVIEW = 6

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

/**
 * Paired horizontal bars for one metric. Bars start at a zero line, so negative values extend to the
 * left instead of being flipped positive. The layout is computed from the rendered width so labels
 * stay legible on narrow screens.
 */
function AnalyticalChart({ rows, metric, sourceYear, targetYear }: { rows: { display_label: string; metrics: AskMetricCell[] }[]; metric: string; sourceYear: number; targetYear: number }) {
  const [ref, width] = useMeasuredWidth<HTMLDivElement>()
  const values = rows
    .map((row) => ({ label: row.display_label, cell: row.metrics.find((cell) => cell.metric === metric) }))
    .filter((entry): entry is { label: string; cell: AskMetricCell } => entry.cell?.state === 'AUTHORITATIVE_CHANGE' && numericValue(entry.cell.source_value) !== null && numericValue(entry.cell.target_value) !== null)
    .slice(0, 12)
    .map(({ label, cell }) => ({ label, cell, source: numericValue(cell.source_value) ?? 0, target: numericValue(cell.target_value) ?? 0 }))
  if (!values.length) return <StateMessage kind="empty">No authoritative numeric cells are available to chart for this metric.</StateMessage>

  const narrow = width < 560
  const labelWidth = narrow ? 0 : Math.min(220, Math.round(width * 0.32))
  const rowHeight = narrow ? 60 : 40
  const barHeight = 9
  const legendHeight = 26
  const axisHeight = 28
  const plotLeft = labelWidth + (narrow ? 2 : 14)
  const plotRight = width - 56
  const plotWidth = Math.max(80, plotRight - plotLeft)
  const minimum = Math.min(0, ...values.flatMap((entry) => [entry.source, entry.target]))
  const maximum = Math.max(0, ...values.flatMap((entry) => [entry.source, entry.target]))
  const span = maximum - minimum || 1
  const x = (value: number) => plotLeft + ((value - minimum) / span) * plotWidth
  const ticks = niceTicks(minimum, maximum, narrow ? 4 : 6)
  const height = legendHeight + values.length * rowHeight + axisHeight
  const labelCharacters = Math.max(8, Math.floor(labelWidth / 7))

  return (
    <div className="w-full min-w-0 overflow-hidden" ref={ref}>
      <svg aria-label={`${metric}: ${sourceYear} and ${targetYear} values for ${values.length} rows`} className="block max-w-full" height={height} role="img" width={width}>
        <g fontFamily="Geist Mono, ui-monospace, monospace" fontSize="12">
          <rect fill={chartColors.ruleStrong} height="10" width="10" x={plotLeft} y="6" />
          <text fill={chartColors.ink2} x={plotLeft + 15} y="15">{sourceYear}</text>
          <rect fill={chartColors.ink} height="10" width="10" x={plotLeft + 70} y="6" />
          <text fill={chartColors.ink2} x={plotLeft + 85} y="15">{targetYear}</text>
        </g>
        {ticks.map((tick) => (
          <g key={tick}>
            <line stroke={tick === 0 ? chartColors.ink : chartColors.rule} strokeWidth={tick === 0 ? 1.25 : 1} x1={x(tick)} x2={x(tick)} y1={legendHeight} y2={height - axisHeight + 4} />
            <text fill={chartColors.ink2} fontFamily="Geist Mono, ui-monospace, monospace" fontSize="12" textAnchor="middle" x={x(tick)} y={height - 8}>
              {formatTick(tick)}
            </text>
          </g>
        ))}
        {values.map(({ label, cell, source, target }, index) => {
          const top = legendHeight + index * rowHeight
          const barsTop = narrow ? top + 24 : top + 8
          const zero = x(0)
          const bar = (value: number, y: number, fill: string) => {
            const end = x(value)
            return (
              <g>
                <rect fill={fill} height={barHeight} width={Math.max(1, Math.abs(end - zero))} x={Math.min(zero, end)} y={y} />
                <text fill={chartColors.ink} fontFamily="Geist Mono, ui-monospace, monospace" fontSize="12" textAnchor={value < 0 ? 'end' : 'start'} x={value < 0 ? end - 4 : end + 4} y={y + barHeight - 1}>
                  {formatTick(value)}
                </text>
              </g>
            )
          }
          return (
            <g key={cell.fact_id}>
              <text fill={chartColors.ink} fontSize="13" x={narrow ? 0 : 0} y={narrow ? top + 14 : top + 21}>
                {narrow ? truncateLabel(label, Math.floor(width / 7)) : truncateLabel(label, labelCharacters)}
              </text>
              {bar(source, barsTop, chartColors.ruleStrong)}
              {bar(target, barsTop + barHeight + 3, chartColors.ink)}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function AskAnalyticalResult({ analysis, sources, numbers, scope = 'evidence' }: { analysis: AskNumericTableAnalysis; sources: AskCitation[]; numbers: Map<string, number>; scope?: string }) {
  const initialTable = Math.max(0, analysis.tables.findIndex((table) => table.table_item_id === analysis.selected_table_item_id))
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
  const rows = useMemo(() => table?.rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [], [page, table])
  const citationsByEvidence = useMemo(() => {
    const map = new Map<string, string[]>()
    sources.forEach((source) => {
      if (!source.evidence_id) return
      map.set(source.evidence_id, [...(map.get(source.evidence_id) ?? []), source.citation_id])
    })
    return map
  }, [sources])
  const citationsByItem = useMemo(() => {
    const map = new Map<string, string[]>()
    sources.forEach((source) => {
      if (!source.comparison_item_id) return
      map.set(source.comparison_item_id, [...(map.get(source.comparison_item_id) ?? []), source.citation_id])
    })
    return map
  }, [sources])
  const cellCitations = (cell: AskMetricCell) => cell.evidence.flatMap((evidence) => citationsByEvidence.get(evidence.evidence_id) ?? [])
  const visibleChanges = showAllChanges ? table?.key_changes : table?.key_changes.slice(0, KEY_CHANGE_PREVIEW)
  if (!table) return null

  return (
    <div className="grid gap-8 [&>*]:min-w-0">
      <div>
        <h3 className="text-base font-semibold">
          {analysis.source_year} to {analysis.target_year} structured comparison
        </h3>
        <p className="measure mt-1 text-sm">{table.deterministic_summary}</p>
        {analysis.tables.length > 1 && (
          <label className="mt-3 grid max-w-md gap-1 text-xs font-medium text-muted">
            Table
            <select className="field font-normal text-graphite" onChange={(event) => setTableIndex(Number(event.target.value))} value={tableIndex}>
              {analysis.tables.map((item, index) => (
                <option key={item.table_item_id} value={index}>
                  Table {index + 1}: {item.dimension_labels.join(' / ')}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      <div>
        {table.key_changes.length ? (
          <>
            <TableFrame standalone caption="Key changes" description="The largest authoritative movements within each requested metric.">
              <thead>
                <tr>
                  <th className={th} scope="col">Metric</th>
                  <th className={th} scope="col">Item</th>
                  <th className={thNum} scope="col">{analysis.source_year}</th>
                  <th className={thNum} scope="col">{analysis.target_year}</th>
                  <th className={thNum} scope="col">Change</th>
                  <th className={th} scope="col">Evidence</th>
                </tr>
              </thead>
              <tbody>
                {visibleChanges?.map((change) => (
                  <tr className={tr} key={change.fact_id}>
                    <td className={tdMuted}>{change.metric}</td>
                    <td className={`${td} min-w-40 break-words font-medium`}>{change.display_label}</td>
                    <td className={tdNum}>{change.source_value}</td>
                    <td className={tdNum}>{change.target_value}</td>
                    <td className={tdNum}>
                      {change.absolute_delta_display}
                      {change.relative_percentage_change_display && <span className="ml-2 text-xs text-muted">{change.relative_percentage_change_display}</span>}
                      {change.percentage_point_delta_display && <span className="ml-2 text-xs text-muted">{change.percentage_point_delta_display}</span>}
                    </td>
                    <td className={td}>
                      <RefMarks ids={citationsByItem.get(change.comparison_item_id) ?? []} numbers={numbers} scope={scope} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </TableFrame>
            {table.key_changes.length > KEY_CHANGE_PREVIEW && (
              <Button className="mt-2" onClick={() => setShowAllChanges((value) => !value)} variant="quiet">
                {showAllChanges ? 'Show fewer' : `Show all ${table.key_changes.length} changes`}
              </Button>
            )}
          </>
        ) : (
          <StateMessage kind="empty">No authoritative numeric changes were available.</StateMessage>
        )}
      </div>

      <div>
        <TableFrame
          standalone
          caption="Comparison table"
          description={`${table.coverage.total_rows} rows in scope, ${table.coverage.matched_rows} match the requested conditions${table.coverage.truncated ? `, ${table.coverage.omitted_rows} matched rows omitted by the response limit` : ''}. Available metrics: ${table.available_metrics.join(', ') || 'none'}. Unavailable: ${table.unavailable_metrics.join(', ') || 'none'}.`}
        >
          <thead>
            <tr>
              <th className={th} scope="col">{table.dimension_labels.join(' / ')}</th>
              <th className={th} scope="col">Metric</th>
              <th className={thNum} scope="col">{analysis.source_year}</th>
              <th className={thNum} scope="col">{analysis.target_year}</th>
              <th className={thNum} scope="col">Change</th>
              <th className={th} scope="col">Evidence</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <Fragment key={row.normalized_key}>
                {row.metrics.map((cell, metricIndex) => (
                  <tr className={tr} key={cell.fact_id}>
                    {metricIndex === 0 && (
                      <th className={`${td} min-w-40 break-words text-left font-medium`} rowSpan={row.metrics.length} scope="rowgroup">
                        {row.display_label}
                      </th>
                    )}
                    <td className={tdMuted}>{cell.metric}</td>
                    {cell.state === 'AUTHORITATIVE_CHANGE' ? (
                      <>
                        <td className={tdNum}>{displayValue(cell.source_raw, cell.source_value)}</td>
                        <td className={tdNum}>{displayValue(cell.target_raw, cell.target_value)}</td>
                        <td className={tdNum}>
                          {cell.absolute_delta_display}
                          {cell.relative_percentage_change_display && <span className="ml-2 text-xs text-muted">{cell.relative_percentage_change_display}</span>}
                          {cell.percentage_point_delta_display && <span className="ml-2 text-xs text-muted">{cell.percentage_point_delta_display}</span>}
                        </td>
                      </>
                    ) : (
                      <td className={tdMuted} colSpan={3}>
                        {unavailableLabels[cell.state] ?? cell.state.replaceAll('_', ' ')}
                      </td>
                    )}
                    <td className={td}>
                      <RefMarks ids={cellCitations(cell)} numbers={numbers} scope={scope} />
                    </td>
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </TableFrame>
        <Pagination className="mt-3" label="Comparison table pages" onPage={setPage} page={page} pageCount={pageCount} />
      </div>

      <div>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold">Authoritative values</h3>
            <p className="measure mt-1 text-xs text-muted">Up to 12 rows with authoritative values for one metric. Bars start at zero, and negative values extend to the left.</p>
          </div>
          {table.available_metrics.length > 1 && (
            <label className="grid gap-1 text-xs font-medium text-muted">
              Metric
              <select className="field font-normal text-graphite" onChange={(event) => setMetric(event.target.value)} value={metric}>
                {table.available_metrics.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        <div className="mt-3">
          <AnalyticalChart metric={metric} rows={table.rows} sourceYear={analysis.source_year} targetYear={analysis.target_year} />
        </div>
      </div>
    </div>
  )
}
