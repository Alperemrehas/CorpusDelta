import { useEffect, useMemo, useState } from 'react'
import { askCorpusDelta, type AskResponse, type AskScopeMode } from '../api/ask'
import { AdvancedDetails } from '../components/AdvancedDetails'
import { BriefBlocks, CoverageStrip, DirectAnswer, KeyFindings, PlanBanner, TechnicalDetails } from '../components/AskBrief'
import { AskAnalyticalResult } from '../components/AskAnalyticalResult'
import { AskTemporalAnalyticalResult } from '../components/AskTemporalAnalyticalResult'
import { AskTemporalPatternResult } from '../components/AskTemporalPatternResult'
import { AskTemporalRankingResult } from '../components/AskTemporalRankingResult'
import { SemanticSearch } from '../components/SemanticSearch'
import { useDocuments } from '../context/DocumentsContext'

export function AskPage() {
  const { documents } = useDocuments()
  const families = useMemo(() => Array.from(new Set(documents.filter((document) => document.status === 'READY').map((document) => document.family_key))).sort(), [documents])
  const [mode, setMode] = useState<AskScopeMode>('FAMILY')
  const [family, setFamily] = useState('')
  const [selectedDocuments, setSelectedDocuments] = useState<string[]>([])
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<AskResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { if (!family && families.length) setFamily(families[0]) }, [families, family])
  const suggestions = ['Who is responsible for the recommendations and what are the deadlines?', 'What changed between the last two editions?', 'How did this topic evolve across the available editions?', 'Which recommendations involve a specific organization?', 'Which recommendations are due in a specific year?']
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setLoading(true); setError(null); setResult(null)
    try { setResult(await askCorpusDelta({ question, scope: { mode, ...(mode === 'FAMILY' ? { family_key: family } : {}), ...(mode === 'DOCUMENTS' ? { document_ids: selectedDocuments } : {}) } })) } catch (reason) { setError(reason instanceof Error ? reason.message : 'Question could not be processed') } finally { setLoading(false) }
  }
  return <div className="grid gap-6"><section className="rounded-3xl border border-cyan-900/60 bg-slate-900/75 p-6 sm:p-8"><div><p className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">Grounded questions</p><h2 className="mt-2 text-2xl font-semibold text-white">Ask across your reports</h2><p className="mt-2 max-w-3xl text-sm leading-6 text-slate-400">Answers are synthesized only from bounded CorpusDelta evidence and deterministic comparison authority.</p></div><form className="mt-6 grid gap-4" onSubmit={(event) => void submit(event)}><div className="grid gap-3 md:grid-cols-[14rem_1fr]"><select className="field" value={mode} onChange={(event) => setMode(event.target.value as AskScopeMode)}><option value="FAMILY">Selected family</option><option value="DOCUMENTS">Selected documents</option><option value="ALL_DOCUMENTS">All indexed documents</option></select>{mode === 'FAMILY' && <select className="field" value={family} onChange={(event) => setFamily(event.target.value)}>{families.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select>}{mode === 'DOCUMENTS' && <select className="field min-h-28" multiple value={selectedDocuments} onChange={(event) => setSelectedDocuments(Array.from(event.target.selectedOptions, (option) => option.value))}>{documents.filter((document) => document.status === 'READY').map((document) => <option key={document.id} value={document.id}>{document.title} · {document.year}</option>)}</select>}{mode === 'ALL_DOCUMENTS' && <p className="self-center text-sm text-slate-400">Search every READY indexed report.</p>}</div><div className="flex gap-3"><input className="field min-w-0 flex-1" required value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about these reports…" /><button className="rounded-lg bg-cyan-300 px-6 py-2 font-semibold text-slate-950 disabled:opacity-40" disabled={loading || (mode === 'FAMILY' && !family) || (mode === 'DOCUMENTS' && !selectedDocuments.length)}>{loading ? 'Grounding…' : 'Ask'}</button></div></form><div className="mt-4 flex flex-wrap gap-2">{suggestions.map((value) => <button className="rounded-full border border-slate-700 px-3 py-1.5 text-left text-xs text-slate-400 hover:border-cyan-700 hover:text-cyan-200" key={value} onClick={() => setQuestion(value)}>{value}</button>)}</div>{error && <p className="mt-5 rounded-lg border border-rose-800 bg-rose-950/30 p-3 text-sm text-rose-200">{error}</p>}</section>{result && <AskResult result={result} />}<details><summary className="cursor-pointer text-sm font-medium text-slate-300">Raw semantic evidence search</summary><div className="mt-4"><SemanticSearch documents={documents} /></div></details></div>
}

function AskResult({ result }: { result: AskResponse }) {
  const sources = Array.from(new Map([...result.supporting_evidence, ...result.citations].map((source) => [source.citation_id, source])).values())
  if (result.status === 'CLARIFICATION_REQUIRED' || result.status === 'UNSUPPORTED_REQUEST') {
    return (
      <section className="grid gap-4 rounded-3xl border border-slate-800 bg-slate-900/65 p-6 sm:p-8">
        <PlanBanner brief={result.brief} plan={result.plan} />
        <TechnicalDetails result={result} />
      </section>
    )
  }
  const analysis = result.analysis
  return (
    <section className="grid gap-6 rounded-3xl border border-slate-800 bg-slate-900/65 p-6 sm:p-8">
      <DirectAnswer result={result} />
      <KeyFindings brief={result.brief} />
      {analysis?.kind === 'NUMERIC_TABLE_COMPARISON' && <AskAnalyticalResult analysis={analysis} sources={sources} />}
      {analysis?.kind === 'MULTI_EDITION_NUMERIC_ANALYSIS' && <AskTemporalAnalyticalResult analysis={analysis} sources={sources} />}
      {analysis?.kind === 'MULTI_EDITION_PATTERN_ANALYSIS' && <AskTemporalPatternResult analysis={analysis} sources={sources} />}
      {analysis?.kind === 'MULTI_EDITION_CHANGE_RANKING' && <AskTemporalRankingResult analysis={analysis} sources={sources} />}
      {!analysis && <BriefBlocks brief={result.brief} sources={sources} />}
      {result.supporting_evidence.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm font-medium text-slate-300">Show retrieved evidence ({result.supporting_evidence.length})</summary>
          <div className="mt-4 grid gap-3">
            {result.supporting_evidence.map((citation) => (
              <article className="rounded-xl border border-slate-800 bg-slate-950/45 p-4" key={citation.citation_id}>
                <div className="flex flex-wrap justify-between gap-2">
                  <p className="text-sm font-medium text-white">{citation.document_title ?? citation.authority_type}{citation.year ? ` · ${citation.year}` : ''}</p>
                  <span className="text-xs text-slate-500">{citation.page_numbers.length ? `pages ${citation.page_numbers.join(', ')}` : citation.authority_type}</span>
                </div>
                {citation.section_title && <p className="mt-1 text-xs text-cyan-300">{citation.section_title}</p>}
                <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-slate-300">{citation.excerpt}</p>
                {citation.structured_data && (
                  <AdvancedDetails summary="Structured authority">
                    <pre className="overflow-auto text-xs text-slate-400">{JSON.stringify(citation.structured_data, null, 2)}</pre>
                  </AdvancedDetails>
                )}
              </article>
            ))}
          </div>
        </details>
      )}
      <CoverageStrip brief={result.brief} limitations={result.limitations} />
      <TechnicalDetails result={result} />
    </section>
  )
}
