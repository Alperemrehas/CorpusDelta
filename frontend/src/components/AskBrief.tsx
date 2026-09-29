import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { AskAnswerBrief, AskBriefBlock, AskCitation, AskPlan, AskResponse, AskSalienceLabel } from '../api/ask'
import { AdvancedDetails } from './AdvancedDetails'

const SALIENCE_LABELS: Record<AskSalienceLabel, string> = {
  LARGEST_INCREASE: 'Largest increase',
  LARGEST_DECREASE: 'Largest decrease',
  LARGEST_ABSOLUTE_CHANGE: 'Largest change',
  REVERSAL: 'Reversal',
  PERSISTENT_INCREASE: 'Increased every edition',
  PERSISTENT_DECREASE: 'Decreased every edition',
  ADDED: 'Added',
  REMOVED: 'Removed',
  NOTABLE_CHANGE: 'Notable change',
  EVIDENCE_GAP: 'Evidence gap',
}

function salienceClasses(label: AskSalienceLabel): string {
  switch (label) {
    case 'LARGEST_INCREASE':
    case 'PERSISTENT_INCREASE':
    case 'ADDED':
      return 'border-emerald-800 bg-emerald-950/40 text-emerald-200'
    case 'LARGEST_DECREASE':
    case 'PERSISTENT_DECREASE':
    case 'REMOVED':
      return 'border-rose-800 bg-rose-950/40 text-rose-200'
    case 'REVERSAL':
      return 'border-violet-800 bg-violet-950/40 text-violet-200'
    case 'EVIDENCE_GAP':
      return 'border-amber-800 bg-amber-950/40 text-amber-200'
    default:
      return 'border-cyan-900 bg-cyan-950/40 text-cyan-200'
  }
}

export function SaliencePills({ labels }: { labels: AskSalienceLabel[] }) {
  if (labels.length === 0) return null
  return (
    <div className="flex flex-wrap gap-2">
      {labels.map((label) => (
        <span className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${salienceClasses(label)}`} key={label}>
          {SALIENCE_LABELS[label]}
        </span>
      ))}
    </div>
  )
}

export function PlanBanner({ plan, brief }: { plan: AskPlan; brief: AskAnswerBrief }) {
  const clarification = plan.status === 'CLARIFICATION_REQUIRED'
  return (
    <div className={`rounded-xl border p-4 ${clarification ? 'border-amber-800 bg-amber-950/20' : 'border-slate-700 bg-slate-950/45'}`}>
      <p className={`text-xs font-semibold uppercase tracking-[0.18em] ${clarification ? 'text-amber-300' : 'text-slate-400'}`}>
        {brief.headline}
      </p>
      <p className="mt-2 text-base leading-7 text-slate-100">{plan.actionable_message ?? brief.direct_answer}</p>
      <p className="mt-2 text-xs text-slate-500">
        Understood as: {plan.intent_label} · {plan.temporal_scope_label}
        {plan.requested_editions.length ? ` · requested ${plan.requested_editions.join(', ')}` : ''}. No retrieval, analysis, or AI synthesis was run.
      </p>
    </div>
  )
}

export function DirectAnswer({ result }: { result: AskResponse }) {
  const brief = result.brief
  const evidenceOnly = result.status === 'EVIDENCE_ONLY'
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold text-white">Direct answer</h2>
        <span className="rounded-full border border-cyan-800 bg-cyan-950/40 px-3 py-1 text-xs text-cyan-200">{brief.headline}</span>
      </div>
      <p className="mt-3 max-w-4xl text-base leading-7 text-slate-100">{brief.direct_answer}</p>
      {evidenceOnly && (
        <p className="mt-2 text-sm text-amber-200">
          AI wording could not be fully validated. The deterministic answer above and its evidence remain authoritative.
        </p>
      )}
      {result.answer && (
        <details className="mt-3 rounded-xl border border-slate-800 bg-slate-950/45 p-4">
          <summary className="cursor-pointer text-sm font-medium text-slate-300">Validated AI wording</summary>
          <div className="mt-3 max-w-4xl space-y-3 text-base leading-7 text-slate-200 [&_li]:ml-5 [&_ol]:list-decimal [&_p]:my-3 [&_table]:w-full [&_table]:border-collapse [&_td]:border [&_td]:border-slate-700 [&_td]:p-2 [&_th]:border [&_th]:border-slate-700 [&_th]:p-2 [&_ul]:list-disc">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{result.answer}</ReactMarkdown>
          </div>
        </details>
      )}
    </div>
  )
}

export function KeyFindings({ brief }: { brief: AskAnswerBrief }) {
  if (brief.key_findings.length === 0) return null
  return (
    <div>
      <h3 className="font-semibold text-white">Key findings</h3>
      <div className="mt-3 grid gap-3">
        {brief.key_findings.map((finding) => (
          <article className="rounded-xl border border-slate-800 bg-slate-950/45 p-4" key={finding.finding_id}>
            <SaliencePills labels={finding.salience} />
            <p className={`text-sm leading-6 text-slate-200 ${finding.salience.length ? 'mt-2' : ''}`}>{finding.statement}</p>
            {finding.citation_ids.length > 0 && (
              <p className="mt-2 text-[11px] text-slate-500">
                {finding.citation_ids.length} evidence reference{finding.citation_ids.length === 1 ? '' : 's'}
              </p>
            )}
          </article>
        ))}
      </div>
    </div>
  )
}

function BlockView({ block, sources }: { block: AskBriefBlock; sources: Map<string, AskCitation> }) {
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-950/35 p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-300">{block.title}</p>
      <div className="mt-3 grid gap-2">
        {block.items.map((item, index) => (
          <div className="rounded-lg border border-slate-800/80 bg-slate-950/50 px-3 py-2" key={`${block.kind}-${index}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-medium text-white">{item.label}</p>
              {item.value_display && <span className="font-mono text-sm text-cyan-300">{item.value_display}</span>}
            </div>
            {item.salience.length > 0 && <div className="mt-1"><SaliencePills labels={item.salience} /></div>}
            {item.detail && <p className="mt-1 whitespace-pre-wrap text-xs leading-5 text-slate-300">{item.detail}</p>}
            {item.citation_ids.length > 0 && (
              <p className="mt-1 text-[11px] text-slate-500">
                {item.citation_ids
                  .map((id) => sources.get(id))
                  .filter((citation): citation is AskCitation => Boolean(citation))
                  .slice(0, 3)
                  .map((citation) => `${citation.document_title ?? citation.authority_type}${citation.year ? ` · ${citation.year}` : ''}${citation.page_numbers.length ? ` · p. ${citation.page_numbers.join(', ')}` : ''}`)
                  .join(' | ')}
              </p>
            )}
          </div>
        ))}
      </div>
      {block.note && <p className="mt-2 text-xs text-slate-500">{block.note}</p>}
    </section>
  )
}

export function BriefBlocks({ brief, sources }: { brief: AskAnswerBrief; sources: AskCitation[] }) {
  if (brief.blocks.length === 0) return null
  const byId = new Map(sources.map((source) => [source.citation_id, source]))
  return (
    <div>
      <h3 className="font-semibold text-white">Analytical detail</h3>
      <div className="mt-3 grid gap-3">
        {brief.blocks.map((block, index) => <BlockView block={block} key={`${block.kind}-${index}`} sources={byId} />)}
      </div>
    </div>
  )
}

export function CoverageStrip({ brief, limitations }: { brief: AskAnswerBrief; limitations: string[] }) {
  const coverage = brief.coverage
  const tags: string[] = []
  if (coverage.bounded) tags.push('Bounded')
  if (coverage.complete === false) tags.push('Incomplete')
  if (coverage.complete === true) tags.push('Complete')
  return (
    <div className="grid gap-3">
      <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-4 text-xs text-slate-400">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold uppercase tracking-[0.14em] text-slate-300">Coverage</span>
          {tags.map((tag) => (
            <span className={`rounded-full border px-2 py-0.5 text-[11px] ${tag === 'Complete' ? 'border-emerald-800 text-emerald-200' : 'border-amber-800 text-amber-200'}`} key={tag}>{tag}</span>
          ))}
        </div>
        <p className="mt-2 text-sm text-slate-300">{coverage.summary}</p>
        <p className="mt-2">
          Editions in scope: {coverage.editions_in_scope.join(', ') || '—'}
          {coverage.editions_represented.length ? ` · represented: ${coverage.editions_represented.join(', ')}` : ''}
          {coverage.missing_editions.length ? ` · missing: ${coverage.missing_editions.join(', ')}` : ''}
        </p>
      </div>
      {limitations.length > 0 && (
        <div>
          <h3 className="font-semibold text-white">Limitations</h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-100">
            {limitations.map((value) => <li key={value}>{value}</li>)}
          </ul>
        </div>
      )}
    </div>
  )
}

export function TechnicalDetails({ result }: { result: AskResponse }) {
  return (
    <AdvancedDetails summary="Technical details">
      <pre className="overflow-auto text-xs text-slate-400">
        {JSON.stringify(
          { plan: result.plan, answer_type: result.answer_type, status: result.status, validation: result.validation, scope: result.scope, brief_shape: result.brief.shape, analysis: result.analysis },
          null,
          2,
        )}
      </pre>
    </AdvancedDetails>
  )
}
