import { Fragment, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { AskTemporalNumericSegment } from '../api/ask'
import { getComparisonItems, type ComparisonItem } from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import { getFamilyTemporalAnalysis, type FamilyTemporalAnalysis, type NumericTemporalSeries, type StructuralTemporalLineage, type TemporalAuthorityReference, type TemporalPair } from '../api/temporal'
import { SegmentChart } from './AskTemporalAnalyticalResult'
import { PairInterpretationStatus } from './PairInterpretationStatus'
import { TemporalEvidenceDrawer } from './TemporalEvidenceDrawer'
import { Button } from './ui/Button'
import { CodeBlock, Disclosure } from './ui/Disclosure'
import { Reading, Readout } from './ui/Readout'
import { Section, Surface } from './ui/Section'
import { StateMessage } from './ui/StateMessage'
import { Pagination, TableFrame, td, tdMuted, tdNum, th, thNum, tr } from './ui/Table'
import { Tag } from './ui/Tag'
import { type Tone, changeTone, readable, statusTone, toneTint } from './ui/tone'
import { familyLabel } from '../lib/families'
import { plural, yearRange } from '../lib/format'

const PAGE_SIZE = 25
type EventFilter = 'ALL' | 'MODIFIED_ACROSS_EDITIONS' | 'CONTINUED' | 'ADDED' | 'REMOVED' | 'REVIEW'
type KindFilter = 'ALL' | 'SECTION' | 'TABLE'

const eventOptions: [EventFilter, string][] = [
  ['ALL', 'All events'],
  ['MODIFIED_ACROSS_EDITIONS', 'Modified'],
  ['CONTINUED', 'Continued'],
  ['ADDED', 'Added'],
  ['REMOVED', 'Removed'],
  ['REVIEW', 'Needs review'],
]

function itemLabel(item: ComparisonItem | undefined, kind: string): string {
  if (!item) return `${readable(kind)} lineage`
  const result = item.result
  for (const key of ['target_heading', 'source_heading', 'heading', 'target_caption', 'source_caption', 'caption', 'title']) {
    if (typeof result[key] === 'string' && result[key]) return result[key]
  }
  const targetPath = Array.isArray(result.target_path) ? result.target_path : []
  const sourcePath = Array.isArray(result.source_path) ? result.source_path : []
  const path = (targetPath.length ? targetPath : sourcePath).filter((value): value is string => typeof value === 'string')
  if (path.length) return path[path.length - 1]
  for (const evidence of item.evidence) {
    for (const key of ['heading', 'caption', 'section_path']) {
      if (typeof evidence.snapshot[key] === 'string' && evidence.snapshot[key]) return String(evidence.snapshot[key])
    }
  }
  return `${readable(kind)} lineage`
}

function pairLabel(pair: TemporalPair): string {
  return pair.comparison_state === 'READY' ? 'Ready' : pair.comparison_state === 'MISSING' ? 'Not run' : 'Stale'
}

/** Editions and the transitions between them, as a wrapping readout rather than a dashboard strip. */
function Timeline({ analysis }: { analysis: FamilyTemporalAnalysis }) {
  const pairsBySource = new Map(analysis.timeline.pairs.map((pair) => [pair.source_year, pair]))
  return (
    <ol aria-label="Edition timeline" className="flex flex-wrap items-center gap-y-3">
      {analysis.timeline.editions.map((edition) => {
        const pair = pairsBySource.get(edition.year)
        return (
          <li className="flex items-center" key={edition.document_id}>
            <Link className="rounded-control border border-border-strong bg-surface px-3 py-1.5 font-mono text-sm font-medium tabular-nums text-graphite hover:border-accent hover:text-accent" to={`/documents/${edition.document_id}`}>
              {edition.year}
            </Link>
            {pair && (
              <span className="mx-2 flex items-center gap-2">
                <span aria-hidden="true" className={`h-px w-5 ${pair.comparison_state === 'READY' ? 'bg-border-strong' : 'border-t border-dashed border-border-strong'}`} />
                <Tag tone={statusTone(pair.comparison_state)}>{pairLabel(pair)}</Tag>
                {pair.comparison_id && pair.comparison_state === 'READY' && (
                  <Link className="text-xs font-medium text-accent hover:underline" to={`/compare/${pair.comparison_id}`}>
                    Open
                  </Link>
                )}
                <span aria-hidden="true" className={`h-px w-5 ${pair.comparison_state === 'READY' ? 'bg-border-strong' : 'border-t border-dashed border-border-strong'}`} />
              </span>
            )}
          </li>
        )
      })}
    </ol>
  )
}

function toSegment(series: NumericTemporalSeries): AskTemporalNumericSegment {
  const years = series.points.map((point) => point.year)
  return {
    series_id: series.series_id,
    normalized_row_key: series.normalized_row_key,
    normalized_column: series.normalized_column,
    first_year: Math.min(...years),
    last_year: Math.max(...years),
    trend: series.trend,
    numeric_kind: series.points[0]?.kind ?? 'NUMBER',
    points: series.points.map((point) => ({
      document_id: point.document_id,
      year: point.year,
      table_id: point.table_id,
      value: point.value,
      raw_value: point.raw_value,
      numeric_kind: point.kind,
      comparison_id: point.authority.comparison_id,
      comparison_item_id: point.authority.comparison_item_id,
      evidence: [],
      citation_ids: [],
    })),
  }
}

function lineageState(lineage: StructuralTemporalLineage): { label: string; tone: Tone } {
  if (lineage.events.some((event) => event.event_type === 'LINEAGE_BREAK')) return { label: 'Needs review', tone: 'uncertain' }
  const last = lineage.events[lineage.events.length - 1]
  if (!last) return { label: 'No events', tone: 'neutral' }
  return { label: readable(last.event_type === 'MODIFIED_ACROSS_EDITIONS' ? 'MODIFIED' : last.event_type), tone: changeTone(last.event_type) }
}

export function FamilyEvolution({ documents, initialFamily, onFamilyChange }: { documents: DocumentSummary[]; initialFamily?: string; onFamilyChange?: (family: string) => void }) {
  const families = useMemo(() => Array.from(new Set(documents.filter((document) => document.status === 'READY').map((document) => document.family_key))).sort((left, right) => left.localeCompare(right)), [documents])
  const [family, setFamily] = useState(initialFamily ?? '')
  const [analysis, setAnalysis] = useState<FamilyTemporalAnalysis | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [seriesId, setSeriesId] = useState('')
  const [authority, setAuthority] = useState<TemporalAuthorityReference | null>(null)
  const [eventFilter, setEventFilter] = useState<EventFilter>('ALL')
  const [kindFilter, setKindFilter] = useState<KindFilter>('ALL')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  const [itemLookup, setItemLookup] = useState<Record<string, ComparisonItem>>({})
  const [labelsPartial, setLabelsPartial] = useState(false)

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
    setLabelsPartial(false)
    let active = true
    void getFamilyTemporalAnalysis(family)
      .then((result) => {
        if (!active) return
        setAnalysis(result)
        setSeriesId(result.lineage.numeric_series[0]?.series_id ?? '')
        setPage(0)
        setExpanded(new Set())
        const ids = result.timeline.pairs.filter((pair) => pair.comparison_state === 'READY' && pair.comparison_id).map((pair) => pair.comparison_id as string)
        void Promise.all(ids.map((id) => getComparisonItems(id)))
          .then((lists) => {
            if (active) setItemLookup(Object.fromEntries(lists.flat().map((item) => [item.id, item])))
          })
          .catch(() => {
            if (active) {
              setItemLookup({})
              setLabelsPartial(true)
            }
          })
      })
      .catch((reason) => {
        if (!active) return
        setAnalysis(null)
        setError(reason instanceof Error ? reason.message : 'Temporal analysis is unavailable.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [family])

  const editions = analysis?.timeline.editions ?? []
  const pairs = analysis?.timeline.pairs ?? []
  const readyPairs = pairs.filter((pair) => pair.comparison_state === 'READY')
  const lineages = useMemo(() => analysis?.lineage.structural_lineages ?? [], [analysis])
  const modifications = lineages.reduce((count, lineage) => count + lineage.events.filter((event) => event.event_type === 'MODIFIED_ACROSS_EDITIONS').length, 0)
  const breaks = analysis?.lineage.breaks ?? []
  const numericSeries = analysis?.lineage.numeric_series ?? []
  const selectedSeries = numericSeries.find((series) => series.series_id === seriesId) ?? numericSeries[0]

  const labelled = useMemo(
    () =>
      lineages.map((lineage) => {
        const reference = lineage.points[0]?.authority.comparison_item_id ?? lineage.events.find((event) => event.authority)?.authority?.comparison_item_id
        return { lineage, label: itemLabel(reference ? itemLookup[reference] : undefined, lineage.kind), state: lineageState(lineage) }
      }),
    [lineages, itemLookup],
  )
  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return labelled
      .filter(({ lineage }) => kindFilter === 'ALL' || lineage.kind === kindFilter)
      .filter(({ lineage }) => (eventFilter === 'ALL' ? true : eventFilter === 'REVIEW' ? lineage.events.some((event) => event.event_type === 'LINEAGE_BREAK') : lineage.events.some((event) => event.event_type === eventFilter)))
      .filter(({ label, lineage }) => !needle || label.toLowerCase().includes(needle) || lineage.lineage_id.toLowerCase().includes(needle))
      .sort((left, right) => left.label.localeCompare(right.label) || left.lineage.lineage_id.localeCompare(right.lineage.lineage_id))
  }, [labelled, kindFilter, eventFilter, search])
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount - 1)
  const rows = filtered.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE)

  function toggle(id: string) {
    setExpanded((previous) => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <div className="grid min-w-0 gap-6">
      {families.length === 0 && (
        <Surface>
          <h2 className="text-lg font-semibold tracking-tight">No families ready for evolution analysis</h2>
          <p className="measure mt-1 text-sm text-muted">Evolution needs at least one family with ready editions. Upload and process report editions first.</p>
          <Link className="mt-3 inline-block text-sm font-medium text-accent hover:underline" to="/documents">
            Go to documents
          </Link>
        </Surface>
      )}

      {families.length > 0 && (
        <Surface>
          <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-3">
            <div className="min-w-0">
              <p className="text-xs font-medium text-muted">Family</p>
              <h2 className="mt-0.5 break-words text-2xl font-semibold tracking-tight">{familyLabel(family)}</h2>
            </div>
            <label className="grid gap-1 text-xs font-medium text-muted">
              Switch family
              <select
                className="field min-w-56 font-normal"
                onChange={(event) => {
                  const selected = event.target.value
                  setFamily(selected)
                  onFamilyChange?.(selected)
                }}
                value={family}
              >
                {families.map((value) => (
                  <option key={value} value={value}>
                    {familyLabel(value)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {loading && (
            <StateMessage className="mt-4" kind="loading">
              Loading deterministic family analysis…
            </StateMessage>
          )}
          {error && (
            <StateMessage className="mt-4" kind="error">
              {error} Analysis appears once two editions of the family are ready and compared.
            </StateMessage>
          )}
          {analysis && !loading && (
            <>
              <Readout className="mt-5 border-t border-border pt-5">
                <Reading label="Editions" note={editions.length ? yearRange(editions.map((edition) => edition.year)) : 'none ready'} value={editions.length} />
                <Reading label="Adjacent comparisons" note={pairs.length ? 'ready' : 'none planned'} value={pairs.length ? `${readyPairs.length} of ${pairs.length}` : '—'} />
                <Reading label="Structural lineages" note={`${modifications} modified across editions`} value={lineages.length} />
                <Reading label="Lineage boundaries" note="need review" value={breaks.length} />
                <Reading label="Numeric series" note="exact values, never interpolated" value={numericSeries.length} />
              </Readout>
              {editions.length > 0 && (
                <div className="mt-5 border-t border-border pt-5">
                  <p className="mb-3 text-xs font-medium text-muted">Edition timeline</p>
                  <Timeline analysis={analysis} />
                </div>
              )}
            </>
          )}
        </Surface>
      )}

      {analysis && !loading && (
        <>
          <Section
            aside={
              <>
                <label className="sr-only" htmlFor="lineage-search">
                  Search lineages
                </label>
                <input
                  className="field w-48 font-normal"
                  id="lineage-search"
                  onChange={(event) => {
                    setSearch(event.target.value)
                    setPage(0)
                  }}
                  placeholder="Search by label"
                  type="search"
                  value={search}
                />
                <label className="sr-only" htmlFor="lineage-kind">
                  Kind
                </label>
                <select
                  className="field font-normal"
                  id="lineage-kind"
                  onChange={(event) => {
                    setKindFilter(event.target.value as KindFilter)
                    setPage(0)
                  }}
                  value={kindFilter}
                >
                  <option value="ALL">Sections and tables</option>
                  <option value="SECTION">Sections</option>
                  <option value="TABLE">Tables</option>
                </select>
                <label className="sr-only" htmlFor="lineage-events">
                  Event type
                </label>
                <select
                  className="field font-normal"
                  id="lineage-events"
                  onChange={(event) => {
                    setEventFilter(event.target.value as EventFilter)
                    setPage(0)
                  }}
                  value={eventFilter}
                >
                  {eventOptions.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </>
            }
            description={`${plural(lineages.length, 'lineage')} traced across editions by deterministic section and table alignment.${labelsPartial ? ' Some labels could not be resolved, so generic kind labels are shown.' : ''}`}
            flush
            id="structural-lineage"
            title="Structural lineage"
          >
            {lineages.length === 0 && <StateMessage className="px-5 py-4" kind="empty">No structural lineages are available for this family.</StateMessage>}
            {lineages.length > 0 && filtered.length === 0 && <StateMessage className="px-5 py-4" kind="empty">No lineages match the current filters.</StateMessage>}
            {filtered.length > 0 && (
              <>
                <TableFrame caption="Structural lineages" captionHidden>
                  <thead>
                    <tr>
                      <th className={th} scope="col">Lineage</th>
                      <th className={th} scope="col">Kind</th>
                      <th className={th} scope="col">Editions</th>
                      <th className={th} scope="col">State</th>
                      <th className={th} scope="col">Events</th>
                      <th className={thNum} scope="col">Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map(({ lineage, label, state }) => {
                      const isOpen = expanded.has(lineage.lineage_id)
                      const years = lineage.points.map((point) => point.year)
                      return (
                        <Fragment key={lineage.lineage_id}>
                          <tr className={`${tr} ${isOpen ? 'bg-accent-tint/40' : ''}`}>
                            <td className={`${td} min-w-56 break-words font-medium`}>{label}</td>
                            <td className={tdMuted}>{readable(lineage.kind)}</td>
                            <td className={`${td} whitespace-nowrap font-mono text-xs tabular-nums`}>{years.length ? yearRange(years) : '—'}</td>
                            <td className={td}>
                              <Tag tone={state.tone}>{state.label}</Tag>
                            </td>
                            <td className={td}>
                              <span className="flex flex-wrap gap-1.5">
                                {lineage.events.map((event, index) => {
                                  const content = (
                                    <>
                                      <span className="font-mono tabular-nums">{event.year}</span> {readable(event.event_type === 'MODIFIED_ACROSS_EDITIONS' ? 'MODIFIED' : event.event_type).toLowerCase()}
                                    </>
                                  )
                                  return event.authority ? (
                                    <button
                                      className={`inline-flex items-center gap-1 rounded-tag px-2 py-0.5 text-xs font-medium transition-colors duration-100 hover:underline ${toneTint[changeTone(event.event_type)]}`}
                                      key={`${event.year}-${event.event_type}-${index}`}
                                      onClick={() => setAuthority(event.authority)}
                                      title="Open evidence"
                                      type="button"
                                    >
                                      {content}
                                    </button>
                                  ) : (
                                    <Tag key={`${event.year}-${event.event_type}-${index}`} tone={changeTone(event.event_type)}>
                                      {content}
                                    </Tag>
                                  )
                                })}
                              </span>
                            </td>
                            <td className={`${td} whitespace-nowrap text-right`}>
                              <Button aria-controls={`lineage-${lineage.lineage_id}`} aria-expanded={isOpen} onClick={() => toggle(lineage.lineage_id)} size="sm" variant="quiet">
                                {isOpen ? 'Hide' : 'Show'}
                              </Button>
                            </td>
                          </tr>
                          {isOpen && (
                            <tr id={`lineage-${lineage.lineage_id}`}>
                              <td className="border-b border-border bg-surface-2 px-4 py-4" colSpan={6}>
                                <p className="text-xs font-medium text-muted">Edition progression</p>
                                <ol className="mt-2 grid gap-1.5">
                                  {lineage.points.map((point) => (
                                    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" key={`${point.year}-${point.entity_id}`}>
                                      <span className="font-mono tabular-nums">{point.year}</span>
                                      <Tag tone={changeTone(point.m4_change_type)}>{readable(point.m4_change_type)}</Tag>
                                      <Button onClick={() => setAuthority(point.authority)} size="sm" variant="quiet">
                                        Evidence
                                      </Button>
                                    </li>
                                  ))}
                                </ol>
                                <Disclosure className="mt-3" summary="Technical identity" technical>
                                  <CodeBlock>{JSON.stringify({ lineage_id: lineage.lineage_id, kind: lineage.kind, entities: lineage.points.map((point) => ({ year: point.year, entity_id: point.entity_id, document_id: point.document_id })) }, null, 2)}</CodeBlock>
                                </Disclosure>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      )
                    })}
                  </tbody>
                </TableFrame>
                <Pagination className="px-4 py-3" label="Lineage pages" onPage={setPage} page={safePage} pageCount={pageCount} />
              </>
            )}
          </Section>

          <Section
            aside={
              numericSeries.length > 1 ? (
                <>
                  <label className="sr-only" htmlFor="numeric-series">
                    Numeric series
                  </label>
                  <select className="field max-w-72 font-normal" id="numeric-series" onChange={(event) => setSeriesId(event.target.value)} value={selectedSeries?.series_id ?? ''}>
                    {numericSeries.map((series) => (
                      <option key={series.series_id} value={series.series_id}>
                        {series.normalized_row_key}, {series.normalized_column}
                      </option>
                    ))}
                  </select>
                </>
              ) : undefined
            }
            description="Exact stored measurements only. Missing editions are never interpolated."
            id="numeric-evolution"
            title="Numeric evolution"
          >
            {!selectedSeries && <StateMessage kind="empty">No authoritative numeric series are available for this family.</StateMessage>}
            {selectedSeries && (
              <div className="grid gap-5">
                <div className="flex flex-wrap items-center gap-3">
                  <h3 className="text-base font-semibold">
                    {selectedSeries.normalized_row_key}, {selectedSeries.normalized_column}
                  </h3>
                  <Tag>{readable(selectedSeries.trend)}</Tag>
                  <span className="font-mono text-xs text-muted">{readable(selectedSeries.points[0]?.kind ?? 'NUMBER')}</span>
                </div>
                <SegmentChart segments={[toSegment(selectedSeries)]} />
                <TableFrame caption="Edition values" standalone>
                  <thead>
                    <tr>
                      <th className={th} scope="col">Edition</th>
                      <th className={thNum} scope="col">Exact value</th>
                      <th className={th} scope="col">Kind</th>
                      <th className={th} scope="col">Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedSeries.points.map((point) => (
                      <tr className={tr} key={`${point.year}-${point.table_id}`}>
                        <th className={`${td} text-left font-mono font-normal tabular-nums`} scope="row">
                          {point.year}
                        </th>
                        <td className={tdNum}>
                          {point.value}
                          {point.kind === 'PERCENT' ? '%' : ''}
                        </td>
                        <td className={tdMuted}>{readable(point.kind)}</td>
                        <td className={td}>
                          <Button onClick={() => setAuthority(point.authority)} size="sm" variant="quiet">
                            Open evidence
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </TableFrame>
              </div>
            )}
          </Section>

          {breaks.length > 0 && (
            <Section description="These deterministic boundaries are not treated as continuous lineage. Each one links to the comparison evidence that defines it." id="lineage-boundaries" title={`${plural(breaks.length, 'lineage boundary', 'lineage boundaries')} need review`} tone="secondary">
              <ul className="grid gap-2">
                {breaks.map((value, index) => (
                  <li className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" key={`${value.source_year}-${value.target_year}-${index}`}>
                    <span className="font-mono tabular-nums">
                      {value.source_year} → {value.target_year}
                    </span>
                    <Tag tone="uncertain">{readable(value.break_type)}</Tag>
                    <span className="text-muted">{readable(value.reason)}</span>
                    {value.authority && (
                      <Button onClick={() => setAuthority(value.authority)} size="sm" variant="quiet">
                        Open evidence
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}

          <Section description="Stored pairwise interpretations are optional model output. They never change the deterministic evolution above." id="evolution-interpretation" title={<span className="inline-flex items-center gap-3">Interpretation <Tag tone="ai">Model output</Tag></span>} tone="secondary">
            {readyPairs.some((pair) => pair.comparison_id) ? (
              <ul className="divide-y divide-border">
                {readyPairs
                  .filter((pair) => pair.comparison_id)
                  .map((pair) => (
                    <PairInterpretationStatus comparisonId={pair.comparison_id as string} key={pair.comparison_id} years={`${pair.source_year} → ${pair.target_year}`} />
                  ))}
              </ul>
            ) : (
              <StateMessage kind="empty">No ready pairwise comparisons exist for this family yet, so there is nothing to interpret.</StateMessage>
            )}
          </Section>

          <Disclosure summary="Technical details" technical>
            <CodeBlock>
              {JSON.stringify(
                {
                  family_key: analysis.family_key,
                  temporal_plan_version: analysis.timeline.temporal_plan_version,
                  temporal_plan_fingerprint: analysis.timeline.temporal_plan_fingerprint,
                  temporal_lineage_version: analysis.lineage.temporal_lineage_version,
                  temporal_lineage_fingerprint: analysis.lineage.temporal_lineage_fingerprint,
                  editions: analysis.timeline.editions,
                  pairs: analysis.timeline.pairs,
                },
                null,
                2,
              )}
            </CodeBlock>
          </Disclosure>
        </>
      )}

      <TemporalEvidenceDrawer authority={authority} documents={documents} onClose={() => setAuthority(null)} />
    </div>
  )
}
