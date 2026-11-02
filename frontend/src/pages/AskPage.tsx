import { useEffect, useMemo, useState } from 'react'
import { askCorpusDelta, type AskResponse, type AskScopeMode } from '../api/ask'
import { BriefBlocks, CoverageStrip, DirectAnswer, EvidenceSection, KeyFindings, PlanBanner, TechnicalDetails } from '../components/AskBrief'
import { AskAnalyticalResult } from '../components/AskAnalyticalResult'
import { AskTemporalAnalyticalResult } from '../components/AskTemporalAnalyticalResult'
import { AskTemporalPatternResult } from '../components/AskTemporalPatternResult'
import { AskTemporalRankingResult } from '../components/AskTemporalRankingResult'
import { SemanticSearch } from '../components/SemanticSearch'
import { Button } from '../components/ui/Button'
import { Disclosure } from '../components/ui/Disclosure'
import { numberReferences } from '../components/ui/evidence'
import { Section, Surface } from '../components/ui/Section'
import { StateMessage } from '../components/ui/StateMessage'
import { useDocuments } from '../context/DocumentsContext'
import { familyLabel } from '../lib/families'

const suggestions = [
  ['What changed between the last two editions?', 'pairwise change'],
  ['How did this topic evolve across the available editions?', 'evolution across editions'],
  ['Which items increased in every edition?', 'temporal pattern'],
  ['Which items are due in a specific year?', 'document lookup'],
  ['Who is responsible for a specific recommendation?', 'document lookup'],
] as const

export function AskPage() {
  const { documents, loading: documentsLoading, error: documentsError } = useDocuments()
  const ready = useMemo(() => documents.filter((document) => document.status === 'READY'), [documents])
  const families = useMemo(() => Array.from(new Set(ready.map((document) => document.family_key))).sort(), [ready])
  const [mode, setMode] = useState<AskScopeMode>('FAMILY')
  const [family, setFamily] = useState('')
  const [selectedDocuments, setSelectedDocuments] = useState<string[]>([])
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<AskResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!family && families.length) setFamily(families[0])
  }, [families, family])

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      setResult(
        await askCorpusDelta({
          question,
          scope: { mode, ...(mode === 'FAMILY' ? { family_key: family } : {}), ...(mode === 'DOCUMENTS' ? { document_ids: selectedDocuments } : {}) },
        }),
      )
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The question could not be processed.')
    } finally {
      setLoading(false)
    }
  }

  const disabled = loading || documentsLoading || Boolean(documentsError) || (mode === 'FAMILY' && !family) || (mode === 'DOCUMENTS' && !selectedDocuments.length)
  const familyEditions = ready.filter((document) => document.family_key === family)
  const familyYears = familyEditions.map((document) => document.year)
  const scopeContext =
    mode === 'FAMILY'
      ? familyEditions.length
        ? `Questions run against ${familyEditions.length} ready ${familyEditions.length === 1 ? 'edition' : 'editions'} of ${familyLabel(family)}${familyYears.length > 1 ? `, ${Math.min(...familyYears)} to ${Math.max(...familyYears)}` : ''}.`
        : 'No ready editions in this family yet.'
      : mode === 'DOCUMENTS'
        ? selectedDocuments.length
          ? `Questions run against ${selectedDocuments.length} selected ${selectedDocuments.length === 1 ? 'document' : 'documents'}.`
          : 'Select one or more documents.'
        : `Questions run against ${ready.length} ready ${ready.length === 1 ? 'document' : 'documents'} across ${families.length} ${families.length === 1 ? 'family' : 'families'}.`

  return (
    <div className="grid min-w-0 gap-6">
      {documentsError && <StateMessage kind="error">{documentsError} Refresh the page once the API is reachable.</StateMessage>}
      {!documentsError && documentsLoading && documents.length === 0 && <StateMessage kind="loading">Loading available documents…</StateMessage>}
      {!documentsError && !documentsLoading && ready.length === 0 && <StateMessage kind="empty">No ready documents are available to question yet. Add and process a document first.</StateMessage>}
      <Surface padded={false}>
        <form aria-busy={loading} className="grid gap-4 p-5" onSubmit={(event) => void submit(event)}>
          <div className="grid gap-3 sm:grid-cols-[13rem_minmax(0,1fr)]">
            <label className="grid gap-1 text-xs font-medium text-muted">
              Scope
              <select className="field font-normal" onChange={(event) => setMode(event.target.value as AskScopeMode)} value={mode}>
                <option value="FAMILY">One family</option>
                <option value="DOCUMENTS">Selected documents</option>
                <option value="ALL_DOCUMENTS">All indexed documents</option>
              </select>
            </label>
            {mode === 'FAMILY' && (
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
            )}
            {mode === 'DOCUMENTS' && (
              <label className="grid gap-1 text-xs font-medium text-muted">
                Documents
                <select className="field min-h-28 font-normal" multiple onChange={(event) => setSelectedDocuments(Array.from(event.target.selectedOptions, (option) => option.value))} value={selectedDocuments}>
                  {ready.map((document) => (
                    <option key={document.id} value={document.id}>
                      {document.year}, {document.title}
                    </option>
                  ))}
                </select>
                <span className="font-normal">Hold Ctrl or Cmd to pick several.</span>
              </label>
            )}
          </div>
          <p className="text-xs text-muted" role="status">
            {scopeContext}
          </p>
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
            <label className="grid gap-1 text-xs font-medium text-muted">
              Question
              <input className="field font-normal" onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about these reports" required value={question} />
            </label>
            <Button disabled={disabled} type="submit" variant="primary">
              {loading ? 'Asking…' : 'Ask'}
            </Button>
          </div>
          {error && <StateMessage kind="error">{error}</StateMessage>}
          {loading && <StateMessage kind="loading">Planning the question, retrieving evidence, and composing the answer…</StateMessage>}
        </form>
        <div className="border-t border-border bg-surface-2 px-5 py-4">
          <p className="text-xs font-medium text-muted">Try a grounded question</p>
          <ul className="mt-1.5 grid gap-x-8 gap-y-1 sm:grid-cols-2">
            {suggestions.map(([value, kind]) => (
              <li className="flex min-w-0 flex-wrap items-baseline gap-x-2" key={value}>
                <Button onClick={() => setQuestion(value)} variant="quiet" wrap>
                  {value}
                </Button>
                <span className="text-xs text-muted">{kind}</span>
              </li>
            ))}
          </ul>
        </div>
      </Surface>

      {result && <AskResult result={result} />}

      <Disclosure summary="Raw semantic evidence search" technical>
        <Surface className="mt-1">
          <SemanticSearch documents={documents} />
        </Surface>
      </Disclosure>
    </div>
  )
}

function AskResult({ result }: { result: AskResponse }) {
  const sources = useMemo(() => Array.from(new Map([...result.supporting_evidence, ...result.citations].map((source) => [source.citation_id, source])).values()), [result])
  const numbers = useMemo(() => numberReferences(sources), [sources])
  if (result.status === 'CLARIFICATION_REQUIRED' || result.status === 'UNSUPPORTED_REQUEST') {
    return (
      <div className="grid gap-6">
        <PlanBanner brief={result.brief} plan={result.plan} />
        <TechnicalDetails result={result} />
      </div>
    )
  }
  const analysis = result.analysis
  return (
    <div className="grid min-w-0 gap-6">
      <DirectAnswer result={result} />
      <KeyFindings brief={result.brief} numbers={numbers} />
      {analysis && (
        <Section id="analytical-detail" title="Analytical detail">
          {analysis.kind === 'NUMERIC_TABLE_COMPARISON' && <AskAnalyticalResult analysis={analysis} numbers={numbers} sources={sources} />}
          {analysis.kind === 'MULTI_EDITION_NUMERIC_ANALYSIS' && <AskTemporalAnalyticalResult analysis={analysis} numbers={numbers} />}
          {analysis.kind === 'MULTI_EDITION_PATTERN_ANALYSIS' && <AskTemporalPatternResult analysis={analysis} numbers={numbers} />}
          {analysis.kind === 'MULTI_EDITION_CHANGE_RANKING' && <AskTemporalRankingResult analysis={analysis} numbers={numbers} />}
        </Section>
      )}
      {!analysis && <BriefBlocks brief={result.brief} numbers={numbers} />}
      <EvidenceSection numbers={numbers} sources={sources} />
      <CoverageStrip brief={result.brief} limitations={result.limitations} />
      <TechnicalDetails result={result} />
    </div>
  )
}
