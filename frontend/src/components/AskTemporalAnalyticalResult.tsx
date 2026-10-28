import type { AskMultiEditionNumericAnalysis, AskTemporalNumericSegment } from '../api/ask'
import { chartColors, formatTick, niceTicks } from './charts'
import { Disclosure } from './ui/Disclosure'
import { RefMarks } from './ui/EvidenceReference'
import { StateMessage } from './ui/StateMessage'
import { TableFrame, td, tdMuted, tdNum, th, thNum, tr } from './ui/Table'
import { readable } from './ui/tone'
import { useMeasuredWidth } from './ui/useMeasuredWidth'

function displayValue(value: unknown, fallback: string, percent: boolean): string {
  const rendered = value === null || value === undefined || value === '' ? fallback : String(value)
  return percent && !rendered.includes('%') ? `${rendered}%` : rendered
}

const segmentStyles = [
  { stroke: chartColors.ink, dash: undefined },
  { stroke: chartColors.ink2, dash: '6 4' },
  { stroke: chartColors.ruleStrong, dash: '2 3' },
]

/** One line per authoritative segment. The value axis starts at zero so differences are not exaggerated. */
export function SegmentChart({ segments }: { segments: AskTemporalNumericSegment[] }) {
  const [ref, width] = useMeasuredWidth<HTMLDivElement>()
  const points = segments.flatMap((segment) => segment.points.map((point) => ({ ...point, numeric: Number(point.value) })))
  if (!points.length || points.some((point) => !Number.isFinite(point.numeric))) {
    return <StateMessage kind="empty">This authoritative series cannot be plotted numerically. The exact values are in the table below.</StateMessage>
  }
  const height = 240
  const paddingLeft = 60
  const paddingRight = 20
  const paddingTop = 22
  const paddingBottom = 30
  const years = Array.from(new Set(points.map((point) => point.year))).sort((left, right) => left - right)
  const values = points.map((point) => point.numeric)
  const minimum = Math.min(0, ...values)
  const maximum = Math.max(0, ...values)
  const span = maximum - minimum || 1
  const plotWidth = width - paddingLeft - paddingRight
  const x = (year: number) => (years.length === 1 ? paddingLeft + plotWidth / 2 : paddingLeft + (years.indexOf(year) * plotWidth) / (years.length - 1))
  const y = (value: number) => paddingTop + ((maximum - value) * (height - paddingTop - paddingBottom)) / span
  const ticks = niceTicks(minimum, maximum, 5)
  const yearStep = Math.max(1, Math.ceil((years.length * 52) / Math.max(1, plotWidth)))
  const showValueLabels = points.length <= 14
  return (
    <div className="w-full min-w-0 overflow-hidden" ref={ref}>
      <svg aria-label={`Authoritative values across ${years.length} editions in ${segments.length} ${segments.length === 1 ? 'segment' : 'segments'}`} className="block max-w-full" height={height} role="img" width={width}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line stroke={tick === 0 ? chartColors.ruleStrong : chartColors.rule} x1={paddingLeft} x2={width - paddingRight} y1={y(tick)} y2={y(tick)} />
            <text fill={chartColors.ink2} fontFamily="Geist Mono, ui-monospace, monospace" fontSize="12" textAnchor="end" x={paddingLeft - 8} y={y(tick) + 4}>
              {formatTick(tick)}
            </text>
          </g>
        ))}
        {years.map((year, index) =>
          index % yearStep === 0 || index === years.length - 1 ? (
            <text fill={chartColors.ink2} fontFamily="Geist Mono, ui-monospace, monospace" fontSize="12" key={year} textAnchor="middle" x={x(year)} y={height - 8}>
              {year}
            </text>
          ) : null,
        )}
        {segments.map((segment, segmentIndex) => {
          const style = segmentStyles[segmentIndex % segmentStyles.length]
          const coordinates = segment.points.map((point) => ({ point, x: x(point.year), y: y(Number(point.value)) }))
          return (
            <g key={segment.series_id}>
              {coordinates.length > 1 && <polyline fill="none" points={coordinates.map((point) => `${point.x},${point.y}`).join(' ')} stroke={style.stroke} strokeDasharray={style.dash} strokeWidth="1.5" />}
              {coordinates.map(({ point, x: pointX, y: pointY }) => (
                <g key={`${segment.series_id}-${point.year}`}>
                  <circle cx={pointX} cy={pointY} fill={chartColors.paper} r="3.5" stroke={style.stroke} strokeWidth="1.5" />
                  {showValueLabels && (
                    <text fill={chartColors.ink} fontFamily="Geist Mono, ui-monospace, monospace" fontSize="12" textAnchor="middle" x={pointX} y={pointY - 9}>
                      {displayValue(point.raw_value, point.value, point.numeric_kind === 'PERCENT')}
                    </text>
                  )}
                </g>
              ))}
            </g>
          )
        })}
      </svg>
      {segments.length > 1 && (
        <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
          {segments.map((segment, index) => {
            const style = segmentStyles[index % segmentStyles.length]
            return (
              <li className="flex items-center gap-2" key={segment.series_id}>
                <svg aria-hidden="true" height="8" width="28">
                  <line stroke={style.stroke} strokeDasharray={style.dash} strokeWidth="1.5" x1="0" x2="28" y1="4" y2="4" />
                </svg>
                Segment {index + 1}, {readable(segment.trend).toLowerCase()}, {segment.first_year} to {segment.last_year}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

export function AskTemporalAnalyticalResult({ analysis, numbers, scope = 'evidence' }: { analysis: AskMultiEditionNumericAnalysis; numbers: Map<string, number>; scope?: string }) {
  const tablePoints = analysis.segments
    .flatMap((segment, segmentIndex) => segment.points.map((point) => ({ segment, segmentIndex, point })))
    .sort((left, right) => left.point.year - right.point.year || left.segmentIndex - right.segmentIndex)
  const coverage = analysis.coverage
  return (
    <div className="grid gap-8 [&>*]:min-w-0">
      <div>
        <h3 className="text-base font-semibold">
          {analysis.entity_label}, {analysis.metric_label}
        </h3>
        <p className="measure mt-1 text-sm">{analysis.deterministic_summary}</p>
        <p className="mt-1 text-xs text-muted">
          {coverage.editions_represented.length} of {coverage.editions_in_scope.length} editions have authoritative values in{' '}
          {coverage.segment_count === 1 ? 'one continuous segment' : `${coverage.segment_count} independent segments`}:{' '}
          {analysis.segments.map((segment, index) => `segment ${index + 1} ${readable(segment.trend).toLowerCase()}`).join(', ')}.
        </p>
      </div>

      <div>
        <h3 className="text-base font-semibold">Multi-edition chart</h3>
        <p className="measure mt-1 text-xs text-muted">Lines connect points only within one authoritative segment. The value axis starts at zero.</p>
        <div className="mt-3">
          <SegmentChart segments={analysis.segments} />
        </div>
      </div>

      <TableFrame standalone caption="Edition values" description="Exact values as stored, with the segment each belongs to and its evidence references.">
        <thead>
          <tr>
            <th className={th} scope="col">Edition</th>
            <th className={thNum} scope="col">Exact value</th>
            <th className={th} scope="col">Kind</th>
            <th className={th} scope="col">Segment</th>
            <th className={th} scope="col">Evidence</th>
          </tr>
        </thead>
        <tbody>
          {tablePoints.map(({ segment, segmentIndex, point }) => (
            <tr className={tr} key={`${segment.series_id}-${point.year}-${point.comparison_item_id}`}>
              <th className={`${td} text-left font-mono font-normal tabular-nums`} scope="row">{point.year}</th>
              <td className={tdNum}>{displayValue(point.raw_value, point.value, point.numeric_kind === 'PERCENT')}</td>
              <td className={tdMuted}>{readable(point.numeric_kind)}</td>
              <td className={tdMuted}>
                Segment {segmentIndex + 1}, {readable(segment.trend).toLowerCase()}
              </td>
              <td className={td}>
                {point.citation_ids.length ? <RefMarks ids={point.citation_ids} numbers={numbers} scope={scope} /> : <span className="text-xs text-muted">Unavailable</span>}
              </td>
            </tr>
          ))}
          {coverage.missing_editions.map((year) => (
            <tr key={`missing-${year}`}>
              <th className={`${td} text-left font-mono font-normal tabular-nums`} scope="row">{year}</th>
              <td className={`${td} text-modified`} colSpan={4}>
                No authoritative numeric value
              </td>
            </tr>
          ))}
        </tbody>
      </TableFrame>

      {analysis.boundaries.length > 0 && (
        <Disclosure summary={`${analysis.boundaries.length} temporal ${analysis.boundaries.length === 1 ? 'boundary' : 'boundaries'}`}>
          <ul className="grid gap-1 text-sm">
            {analysis.boundaries.map((boundary, index) => (
              <li className="border-l-2 border-modified pl-3" key={`${boundary.source_year}-${boundary.target_year}-${index}`}>
                <span className="font-mono text-xs tabular-nums">{boundary.source_year} to {boundary.target_year}</span>: {readable(boundary.reason)}
              </li>
            ))}
          </ul>
        </Disclosure>
      )}
    </div>
  )
}
