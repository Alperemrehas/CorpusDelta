import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { EditionsTable } from '../components/EditionsTable'
import { SystemStatus } from '../components/SystemStatus'
import { Disclosure } from '../components/ui/Disclosure'
import { Section, Surface } from '../components/ui/Section'
import { StateMessage } from '../components/ui/StateMessage'
import { useDocuments } from '../context/DocumentsContext'
import { useFamilyAnalysis } from '../hooks/useFamilyAnalysis'
import { familyLabel, sortEditions } from '../lib/families'

function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : pluralForm}`
}

/** One reading in the corpus summary: a small label over a value. Readings share one surface and a rule, never separate cards. */
function Reading({ label, value, note }: { label: string; value: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="min-w-0 lg:border-l lg:border-border lg:pl-4 lg:first:border-l-0 lg:first:pl-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 font-mono text-xl leading-7 tabular-nums text-graphite">{value}</dd>
      {note && <dd className="text-xs text-muted">{note}</dd>}
    </div>
  )
}

export function OverviewPage() {
  const { documents, loading, error } = useDocuments()
  const families = useMemo(() => Array.from(new Set(documents.map((document) => document.family_key))).sort(), [documents])
  const [family, setFamily] = useState('')
  useEffect(() => {
    if (!families.includes(family)) setFamily(families[0] ?? '')
  }, [families, family])
  const { analysis, state } = useFamilyAnalysis(family)

  const editions = useMemo(() => sortEditions(documents.filter((document) => document.family_key === family)), [documents, family])
  const ready = editions.filter((document) => document.status === 'READY')
  const pending = editions.filter((document) => document.status === 'UPLOADED' || document.status === 'PROCESSING')
  const failed = editions.filter((document) => document.status === 'FAILED')
  const years = ready.map((document) => document.year)
  const pairs = analysis?.timeline.pairs ?? []
  const readyPairs = pairs.filter((pair) => pair.comparison_state === 'READY')
  const modifications = analysis?.lineage.structural_lineages.reduce((total, lineage) => total + lineage.events.filter((event) => event.event_type === 'MODIFIED_ACROSS_EDITIONS').length, 0) ?? 0
  const boundaries = analysis?.lineage.breaks.length ?? 0
  const numericSeries = analysis?.lineage.numeric_series.length ?? 0

  const actions = [
    ['/ask', 'Ask the reports', 'A direct answer with numbered evidence, deterministic analysis, and stated coverage.'],
    ['/compare', 'Compare two editions', 'Section, table, and numeric changes between any two ready editions.'],
    [family ? `/evolution/${encodeURIComponent(family)}` : '/evolution', 'Follow the family over time', 'Structure and numeric series across every edition, including where lineage breaks.'],
    ['/documents', 'Add or manage documents', 'Upload new editions and watch ingestion status.'],
  ] as const

  const ingestionNote = [pending.length ? `${plural(pending.length, 'edition')} still processing` : null, failed.length ? `${plural(failed.length, 'failed ingestion')}` : null].filter(Boolean).join(', ')

  return (
    <div className="grid min-w-0 gap-6">
      {error && <StateMessage kind="error">{error}</StateMessage>}
      {!error && loading && documents.length === 0 && <StateMessage kind="loading">Loading documents…</StateMessage>}
      {!error && !loading && documents.length === 0 && (
        <Surface>
          <h2 className="text-lg font-semibold tracking-tight">No documents yet</h2>
          <p className="measure mt-1 text-sm text-muted">
            Upload the first edition of a recurring report to start a family. Comparisons and evolution analysis become available once two editions are ready.
          </p>
          <Link className="mt-3 inline-block text-sm font-medium text-accent hover:underline" to="/documents">
            Upload a document
          </Link>
        </Surface>
      )}

      {documents.length > 0 && (
        <Surface>
          <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-3">
            <div className="min-w-0">
              <p className="text-xs font-medium text-muted">Family</p>
              <h2 className="mt-0.5 break-words text-2xl font-semibold tracking-tight" id="family-summary">
                {familyLabel(family)}
              </h2>
            </div>
            {families.length > 1 && (
              <label className="grid gap-1 text-xs font-medium text-muted">
                Switch family
                <select className="field min-w-56 font-normal" onChange={(event) => setFamily(event.target.value)} value={family}>
                  {families.map((value) => (
                    <option key={value} value={value}>
                      {familyLabel(value)}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          <dl className="mt-5 grid grid-cols-2 gap-x-4 gap-y-5 border-t border-border pt-5 sm:grid-cols-3 lg:grid-cols-5">
            <Reading label="Ready editions" note={years.length > 1 ? `${Math.min(...years)} to ${Math.max(...years)}` : years.length === 1 ? String(years[0]) : 'none yet'} value={ready.length} />
            <Reading
              label="Adjacent comparisons"
              note={state === 'loading' ? 'checking' : state === 'unavailable' ? 'no analysis yet' : pairs.length ? 'ready' : 'none planned'}
              value={state === 'ready' && pairs.length ? `${readyPairs.length} of ${pairs.length}` : '—'}
            />
            <Reading label="Structural changes" note="across all editions" value={state === 'ready' ? modifications : '—'} />
            <Reading label="Lineage boundaries" note="need review" value={state === 'ready' ? boundaries : '—'} />
            <Reading label="Numeric series" note="tracked across editions" value={state === 'ready' ? numericSeries : '—'} />
          </dl>
          {ingestionNote && (
            <p className="mt-4 text-sm text-modified">
              {ingestionNote.charAt(0).toUpperCase() + ingestionNote.slice(1)}.{' '}
              <Link className="text-accent hover:underline" to="/documents">
                Review documents
              </Link>
            </p>
          )}
          {state === 'unavailable' && (
            <StateMessage className="mt-4" kind="empty">
              Temporal analysis is not available for this family yet. It appears once two editions are ready.
            </StateMessage>
          )}
        </Surface>
      )}

      {editions.length > 0 && (
        <div className="grid min-w-0 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] lg:items-start">
          <Section description="Ingestion status and whether the comparison with the previous edition has been computed." flush id="editions" title="Editions">
            <EditionsTable caption={`Editions of ${familyLabel(family)}`} editions={editions} pairs={pairs} />
          </Section>

          <Section flush id="start-here" title="Start here">
            <ul className="divide-y divide-border">
              {actions.map(([to, label, description]) => (
                <li key={label}>
                  <Link className="group block px-5 py-3 transition-colors duration-100 hover:bg-surface-2" to={to}>
                    <span className="flex items-center justify-between gap-3 text-sm font-medium text-graphite group-hover:text-accent">
                      {label}
                      <svg aria-hidden="true" className="h-3.5 w-3.5 shrink-0 text-muted" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" viewBox="0 0 16 16">
                        <path d="M6 3l5 5-5 5" />
                      </svg>
                    </span>
                    <span className="mt-0.5 block text-sm text-muted">{description}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
        </div>
      )}

      <Disclosure summary="System details" technical>
        <SystemStatus />
      </Disclosure>
    </div>
  )
}
