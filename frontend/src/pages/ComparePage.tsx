import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { createComparison } from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import { EditionsTable } from '../components/EditionsTable'
import { Button } from '../components/ui/Button'
import { Section, Surface } from '../components/ui/Section'
import { StateMessage } from '../components/ui/StateMessage'
import { Tag } from '../components/ui/Tag'
import { useDocuments } from '../context/DocumentsContext'
import { useFamilyAnalysis } from '../hooks/useFamilyAnalysis'
import { familyLabel, sortEditions } from '../lib/families'

const outputs = [
  ['Section changes', 'Headings, levels, positions, and prose compared after deterministic alignment of the document structure.'],
  ['Table changes', 'Columns added or removed, row counts, and value changes for every aligned table.'],
  ['Numeric findings', 'Cell-level differences with absolute and relative change, each tied to the page it came from.'],
  ['Evidence', 'Every finding keeps its source and target page references, so nothing has to be taken on trust.'],
] as const

function optionLabel(document: DocumentSummary): string {
  return `${document.year}, ${document.title}`
}

export function ComparePage() {
  const { documents, loading, error: documentsError } = useDocuments()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const requestedFamily = searchParams.get('family') ?? ''
  const families = useMemo(() => Array.from(new Set(documents.map((document) => document.family_key))).sort(), [documents])
  const [family, setFamily] = useState(requestedFamily)
  useEffect(() => {
    if (!families.includes(family)) setFamily(families.includes(requestedFamily) ? requestedFamily : families[0] ?? '')
  }, [families, family, requestedFamily])
  const editions = useMemo(() => sortEditions(documents.filter((document) => document.family_key === family)), [documents, family])
  const ready = useMemo(() => editions.filter((document) => document.status === 'READY'), [editions])
  const { analysis, state } = useFamilyAnalysis(family)
  const pairs = useMemo(() => analysis?.timeline.pairs ?? [], [analysis])

  const [a, setA] = useState('')
  const [b, setB] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  useEffect(() => {
    setA('')
    setB('')
    setError(null)
  }, [family])

  const selectedA = ready.find((document) => document.id === a)
  const selectedB = ready.find((document) => document.id === b)
  const ordered = selectedA && selectedB ? [selectedA, selectedB].sort((left, right) => left.year - right.year) : null
  const eligibility = useMemo(() => {
    if (ready.length < 2) return 'This family needs at least two ready editions before a comparison can run.'
    if (!selectedA || !selectedB) return 'Choose a source and a target edition.'
    if (selectedA.id === selectedB.id) return 'Choose two different editions.'
    if (selectedA.year === selectedB.year) return 'Choose editions from different years.'
    return `Ready to compare ${Math.min(selectedA.year, selectedB.year)} to ${Math.max(selectedA.year, selectedB.year)}.`
  }, [ready.length, selectedA, selectedB])
  const eligible = eligibility.startsWith('Ready')
  const existing = ordered ? pairs.find((pair) => pair.source_year === ordered[0].year && pair.target_year === ordered[1].year) : undefined

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!eligible) return
    setSubmitting(true)
    setError(null)
    try {
      const result = await createComparison(a, b)
      void navigate(`/compare/${result.id}`)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Comparison could not be started.')
    } finally {
      setSubmitting(false)
    }
  }

  const options = ready.map((document) => (
    <option key={document.id} value={document.id}>
      {optionLabel(document)}
    </option>
  ))

  const readyYears = ready.map((document) => document.year)
  const readyPairs = pairs.filter((pair) => pair.comparison_state === 'READY').length

  return (
    <div className="grid min-w-0 gap-6">
      {documentsError && <StateMessage kind="error">{documentsError} Refresh the page once the API is reachable.</StateMessage>}
      {loading && documents.length === 0 && <StateMessage kind="loading">Loading documents…</StateMessage>}
      {!loading && !documentsError && documents.length === 0 && (
        <Surface>
          <h2 className="text-lg font-semibold tracking-tight">No documents yet</h2>
          <p className="measure mt-1 text-sm text-muted">Upload at least two editions of a report family to compare them.</p>
          <Link className="mt-3 inline-block text-sm font-medium text-accent hover:underline" to="/documents">
            Upload a document
          </Link>
        </Surface>
      )}

      {documents.length > 0 && (
        <Surface className="p-0" padded={false}>
          <form className="grid gap-5 p-5" onSubmit={(event) => void submit(event)}>
            <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)] lg:items-end">
              <label className="grid gap-1 text-xs font-medium text-muted">
                Family
                <select className="field font-normal" onChange={(event) => setFamily(event.target.value)} value={family}>
                  {families.map((value) => (
                    <option key={value} value={value}>
                      {familyLabel(value)}
                    </option>
                  ))}
                </select>
              </label>
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto] sm:items-end">
                <label className="grid gap-1 text-xs font-medium text-muted">
                  Source edition
                  <select className="field font-normal" disabled={ready.length < 2} onChange={(event) => setA(event.target.value)} value={a}>
                    <option value="">Choose an edition</option>
                    {options}
                  </select>
                </label>
                <span aria-hidden="true" className="hidden pb-2 text-muted sm:block">
                  <svg className="h-4 w-4" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" viewBox="0 0 16 16">
                    <path d="M2 8h12M9 3l5 5-5 5" />
                  </svg>
                </span>
                <label className="grid gap-1 text-xs font-medium text-muted">
                  Target edition
                  <select className="field font-normal" disabled={ready.length < 2} onChange={(event) => setB(event.target.value)} value={b}>
                    <option value="">Choose an edition</option>
                    {options}
                  </select>
                </label>
                <Button disabled={!eligible || submitting} type="submit" variant="primary">
                  {submitting ? 'Starting…' : 'Compare'}
                </Button>
              </div>
            </div>
            <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-t border-border pt-4 text-sm" role="status">
              <p className={eligible ? 'text-added' : 'text-muted'}>
                {eligibility}
                {eligible && existing?.comparison_state === 'READY' && existing.comparison_id && (
                  <span className="text-muted">
                    {' '}
                    This pair has already been compared.{' '}
                    <Link className="text-accent hover:underline" to={`/compare/${existing.comparison_id}`}>
                      Open the existing comparison
                    </Link>
                    , or run it again.
                  </span>
                )}
              </p>
              <p className="font-mono text-xs tabular-nums text-muted">
                {ready.length} ready{readyYears.length > 1 ? `, ${Math.min(...readyYears)} to ${Math.max(...readyYears)}` : ''}
                {state === 'ready' && pairs.length > 0 ? `, ${readyPairs} of ${pairs.length} adjacent comparisons ready` : ''}
              </p>
            </div>
            {error && <StateMessage kind="error">{error}</StateMessage>}
          </form>
        </Surface>
      )}

      {editions.length > 0 && (
        <Section
          aside={state === 'loading' ? <StateMessage kind="loading">Checking comparison readiness…</StateMessage> : undefined}
          description="Pick editions here or with the selectors above. Readiness comes from the stored comparison plan for this family."
          flush
          id="family-editions"
          title={`Editions in ${familyLabel(family)}`}
        >
          <EditionsTable
            actionsHeader="Use as"
            caption={`Editions in ${familyLabel(family)}`}
            editions={editions}
            pairs={pairs}
            rowActions={(document) => {
              if (document.status !== 'READY') return <span className="text-xs text-muted">Not ready</span>
              const isSource = document.id === a
              const isTarget = document.id === b
              return (
                <span className="inline-flex items-center gap-2">
                  {isSource ? (
                    <Tag tone="accent">Source</Tag>
                  ) : (
                    <Button onClick={() => setA(document.id)} size="sm" variant="quiet">
                      Source
                    </Button>
                  )}
                  {isTarget ? (
                    <Tag tone="accent">Target</Tag>
                  ) : (
                    <Button onClick={() => setB(document.id)} size="sm" variant="quiet">
                      Target
                    </Button>
                  )}
                </span>
              )
            }}
          />
        </Section>
      )}

      <Section description="Every comparison is deterministic. The model is never involved in computing these results." id="comparison-outputs" title="What a comparison produces" tone="secondary">
        <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
          {outputs.map(([term, detail]) => (
            <div key={term}>
              <dt className="text-sm font-medium">{term}</dt>
              <dd className="mt-0.5 text-sm text-muted">{detail}</dd>
            </div>
          ))}
        </dl>
      </Section>
    </div>
  )
}
