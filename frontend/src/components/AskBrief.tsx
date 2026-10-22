import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { AskAnswerBrief, AskBriefBlock, AskCitation, AskPlan, AskResponse, AskSalienceLabel } from '../api/ask'
import { CodeBlock, Disclosure } from './ui/Disclosure'
import { EvidenceList, EvidenceReference, RefMarks } from './ui/EvidenceReference'
import { Section, Surface } from './ui/Section'
import { TableFrame, td, tdNum, th, thNum, tr } from './ui/Table'
import { type Tone, readable, toneText } from './ui/tone'

const salienceWords: Record<AskSalienceLabel, string> = {
  LARGEST_INCREASE: 'largest increase',
  LARGEST_DECREASE: 'largest decrease',
  LARGEST_ABSOLUTE_CHANGE: 'largest change',
  REVERSAL: 'reversal',
  PERSISTENT_INCREASE: 'increased in every edition',
  PERSISTENT_DECREASE: 'decreased in every edition',
  ADDED: 'added',
  REMOVED: 'removed',
  NOTABLE_CHANGE: 'notable change',
  EVIDENCE_GAP: 'evidence gap',
}

function salienceTone(label: AskSalienceLabel): Tone {
  switch (label) {
    case 'ADDED':
      return 'added'
    case 'REMOVED':
      return 'removed'
    case 'EVIDENCE_GAP':
      return 'modified'
    case 'REVERSAL':
      return 'uncertain'
    default:
      return 'neutral'
  }
}

/** Salience is quiet metadata: lower-case words after the statement, coloured only when the word carries meaning. */
function SalienceText({ labels }: { labels: AskSalienceLabel[] }) {
  if (labels.length === 0) return null
  return (
    <span className="text-xs text-muted">
      {labels.map((label, index) => (
        <span key={label}>
          {index > 0 && ', '}
          <span className={toneText[salienceTone(label)]}>{salienceWords[label]}</span>
        </span>
      ))}
    </span>
  )
}

function planLine(plan: AskPlan): string {
  const parts = [plan.intent_label, plan.temporal_scope_label.toLowerCase()]
  if (plan.requested_editions.length) parts.push(`requested ${plan.requested_editions.join(', ')}`)
  return parts.join(', ')
}

export function PlanBanner({ plan, brief }: { plan: AskPlan; brief: AskAnswerBrief }) {
  const clarification = plan.status === 'CLARIFICATION_REQUIRED'
  return (
    <Surface>
      <section aria-labelledby="plan-outcome">
        <h2 className="text-lg font-semibold tracking-tight" id="plan-outcome">
          {clarification ? 'Clarification needed' : 'Not supported'}
        </h2>
        <div className={`mt-3 border-l-[3px] pl-4 ${clarification ? 'border-modified' : 'border-border-strong'}`}>
          <p className="text-base font-medium">{brief.headline}</p>
          <p className="measure mt-1 text-lg leading-7">{plan.actionable_message ?? brief.direct_answer}</p>
        </div>
        <p className="mt-3 text-xs text-muted">Understood as {planLine(plan)}. No retrieval, analysis, or model synthesis was run.</p>
      </section>
    </Surface>
  )
}

export function DirectAnswer({ result }: { result: AskResponse }) {
  const brief = result.brief
  const plan = result.plan
  const evidenceOnly = result.status === 'EVIDENCE_ONLY'
  return (
    <section aria-labelledby="direct-answer" className="min-w-0 overflow-hidden rounded-surface border border-border bg-surface shadow-surface">
      <div className="flex gap-4 p-5">
        <span aria-hidden="true" className="w-1 shrink-0 self-stretch rounded-full bg-accent" />
        <div className="min-w-0 flex-1">
          <h2 className="text-xs font-medium text-muted" id="direct-answer">
            Direct answer
          </h2>
          <p className="mt-1.5 text-base font-semibold tracking-tight">{brief.headline}</p>
          <p className="measure mt-1.5 text-lg leading-7 text-graphite">{brief.direct_answer}</p>
          <p className="mt-3 text-xs text-muted">
            Understood as {planLine(plan)}. Authority: {plan.authority_label.toLowerCase()}.
            {evidenceOnly && ' Model wording could not be fully validated; the deterministic answer and its evidence remain authoritative.'}
          </p>
        </div>
      </div>
      {result.answer && (
        <Disclosure className="border-t border-border bg-surface-2 px-5 py-3" summary="Validated model wording">
          <div className="measure border-l-[3px] border-ai pl-4 text-base leading-7 [&_li]:ml-5 [&_ol]:list-decimal [&_p]:my-2 [&_table]:my-3 [&_table]:w-full [&_table]:border-collapse [&_td]:border-b [&_td]:border-border [&_td]:py-1 [&_td]:pr-3 [&_td]:align-top [&_th]:border-b [&_th]:border-border-strong [&_th]:py-1 [&_th]:pr-3 [&_th]:text-left [&_th]:text-xs [&_th]:font-medium [&_th]:text-muted [&_ul]:list-disc">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{result.answer}</ReactMarkdown>
          </div>
        </Disclosure>
      )}
    </section>
  )
}

export function KeyFindings({ brief, numbers, scope = 'evidence' }: { brief: AskAnswerBrief; numbers: Map<string, number>; scope?: string }) {
  if (brief.key_findings.length === 0) return null
  return (
    <Section description="Ordered by salience. Numbers in brackets point to the evidence list below." id="key-findings" title="Key findings">
      <ol className="grid gap-3">
        {brief.key_findings.map((finding, index) => (
          <li className="grid min-w-0 grid-cols-[2rem_minmax(0,1fr)] gap-x-2" key={finding.finding_id}>
            <span className="mt-0.5 inline-flex h-6 w-6 items-center justify-center rounded-tag bg-neutral-tint font-mono text-xs tabular-nums text-muted">{index + 1}</span>
            <div className="min-w-0">
              <p className="measure text-base leading-6">
                {finding.statement} <RefMarks className="ml-1" ids={finding.citation_ids} numbers={numbers} scope={scope} />
              </p>
              <SalienceText labels={finding.salience} />
            </div>
          </li>
        ))}
      </ol>
    </Section>
  )
}

function BlockTable({ block, numbers, scope }: { block: AskBriefBlock; numbers: Map<string, number>; scope: string }) {
  const hasValues = block.items.some((item) => item.value_display)
  const hasYears = block.items.some((item) => item.years.length)
  return (
    <TableFrame caption={block.title} className="mt-4 first:mt-0" description={block.note ?? undefined} standalone>
      <thead>
        <tr>
          <th className={th} scope="col">
            Item
          </th>
          {hasYears && (
            <th className={th} scope="col">
              Editions
            </th>
          )}
          {hasValues && (
            <th className={thNum} scope="col">
              Value
            </th>
          )}
          <th className={th} scope="col">
            Evidence
          </th>
        </tr>
      </thead>
      <tbody>
        {block.items.map((item, index) => (
          <tr className={tr} key={`${block.kind}-${index}`}>
            <td className={`${td} min-w-48`}>
              <span className="break-words">{item.label}</span>
              {item.salience.length > 0 && (
                <>
                  {' '}
                  <SalienceText labels={item.salience} />
                </>
              )}
              {item.detail && <p className="measure mt-0.5 whitespace-pre-wrap text-xs text-muted">{item.detail}</p>}
            </td>
            {hasYears && <td className={`${td} whitespace-nowrap font-mono text-xs tabular-nums`}>{item.years.join(', ')}</td>}
            {hasValues && <td className={tdNum}>{item.value_display ?? ''}</td>}
            <td className={td}>
              <RefMarks ids={item.citation_ids} numbers={numbers} scope={scope} />
            </td>
          </tr>
        ))}
      </tbody>
    </TableFrame>
  )
}

export function BriefBlocks({ brief, numbers, scope = 'evidence' }: { brief: AskAnswerBrief; numbers: Map<string, number>; scope?: string }) {
  if (brief.blocks.length === 0) return null
  return (
    <Section id="analytical-detail" title="Analytical detail">
      {brief.blocks.map((block, index) => (
        <BlockTable block={block} key={`${block.kind}-${index}`} numbers={numbers} scope={scope} />
      ))}
    </Section>
  )
}

function citationSide(citation: AskCitation): string | null {
  const side = citation.structured_data?.side
  return side === 'SOURCE' || side === 'TARGET' ? side : null
}

export function EvidenceSection({ sources, numbers, scope = 'evidence' }: { sources: AskCitation[]; numbers: Map<string, number>; scope?: string }) {
  if (sources.length === 0) return null
  return (
    <Section description={`${sources.length} ${sources.length === 1 ? 'reference' : 'references'}. The numbers match the citations in the findings and tables above.`} id="evidence" title="Evidence">
      <EvidenceList>
        {sources.map((citation, index) => (
          <EvidenceReference
            excerpt={citation.excerpt}
            index={numbers.get(citation.citation_id) ?? index + 1}
            key={citation.citation_id}
            meta={{
              side: citationSide(citation),
              title: citation.document_title ?? readable(citation.authority_type),
              year: citation.year,
              pages: citation.page_numbers,
              section: citation.section_title,
            }}
            scope={scope}
          >
            {citation.structured_data && (
              <Disclosure className="mt-1" summary="Structured authority" technical>
                <CodeBlock>{JSON.stringify(citation.structured_data, null, 2)}</CodeBlock>
              </Disclosure>
            )}
          </EvidenceReference>
        ))}
      </EvidenceList>
    </Section>
  )
}

function EditionStrip({ inScope, represented, missing }: { inScope: number[]; represented: number[]; missing: number[] }) {
  const years = Array.from(new Set([...inScope, ...represented, ...missing])).sort((left, right) => left - right)
  if (!years.length) return null
  const representedSet = new Set(represented)
  const missingSet = new Set(missing)
  return (
    <ol aria-label="Editions in scope" className="mt-2 flex flex-wrap gap-1.5 font-mono text-xs tabular-nums">
      {years.map((year) => {
        const state = representedSet.has(year) ? 'represented' : missingSet.has(year) ? 'missing' : 'in scope'
        return (
          <li
            aria-label={`${year}, ${state}`}
            className={`rounded-tag border px-2 leading-5 ${state === 'represented' ? 'border-graphite bg-graphite text-white' : state === 'missing' ? 'border-dashed border-modified text-modified' : 'border-border-strong text-muted'}`}
            key={year}
            title={state}
          >
            {year}
          </li>
        )
      })}
    </ol>
  )
}

export function CoverageStrip({ brief, limitations }: { brief: AskAnswerBrief; limitations: string[] }) {
  const coverage = brief.coverage
  const state = coverage.complete === true ? 'Coverage is complete.' : coverage.complete === false ? 'Coverage is incomplete.' : null
  return (
    <Section id="coverage" title="Coverage and limitations">
      <p className="measure text-sm">
        {state && <span className={coverage.complete ? 'text-added' : 'text-modified'}>{state} </span>}
        {coverage.bounded && <span className="text-modified">Bounded result. </span>}
        {coverage.summary}
      </p>
      <EditionStrip inScope={coverage.editions_in_scope} missing={coverage.missing_editions} represented={coverage.editions_represented} />
      {(coverage.editions_in_scope.length > 0 || coverage.missing_editions.length > 0) && (
        <p className="mt-1 text-xs text-muted">Filled years are represented in the answer. Dashed years are in scope but have no authoritative value.</p>
      )}
      {limitations.length > 0 && (
        <ul className="measure mt-4 list-disc space-y-1 pl-5 text-sm">
          {limitations.map((value) => (
            <li key={value}>{value}</li>
          ))}
        </ul>
      )}
    </Section>
  )
}

export function TechnicalDetails({ result }: { result: AskResponse }) {
  return (
    <Disclosure summary="Technical details" technical>
      <CodeBlock>
        {JSON.stringify(
          { plan: result.plan, answer_type: result.answer_type, status: result.status, validation: result.validation, scope: result.scope, brief_shape: result.brief.shape, analysis: result.analysis },
          null,
          2,
        )}
      </CodeBlock>
    </Disclosure>
  )
}
