import { useCallback, useEffect, useMemo, useState } from 'react'
import type { Comparison } from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import {
  createInterpretation,
  getInterpretation,
  getInterpretationPackets,
  getInterpretationStatus,
  retryInterpretation,
  type InterpretationClaim,
  type InterpretationContradiction,
  type InterpretationEvidence,
  type InterpretationPacket,
  type InterpretationPacketList,
  type InterpretationResultResponse,
  type InterpretationStatusResponse,
  type Level2GroundedTheme,
} from '../api/interpretations'
import { Button } from './ui/Button'
import { CodeBlock, Disclosure } from './ui/Disclosure'
import { EvidenceList, EvidenceReference } from './ui/EvidenceReference'
import { Section } from './ui/Section'
import { StateMessage } from './ui/StateMessage'
import { Pagination } from './ui/Table'
import { Tag } from './ui/Tag'
import { assessmentTone, currentnessTone, readable } from './ui/tone'

const packetPageSize = 6

type SideDocuments = Record<'SOURCE' | 'TARGET', DocumentSummary | undefined>

function formatDate(value: string | null): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

function snapshotText(snapshot: Record<string, unknown>): string {
  if (typeof snapshot.text_excerpt === 'string') return snapshot.text_excerpt
  if (typeof snapshot.excerpt === 'string') return snapshot.excerpt
  if (snapshot.raw_value !== undefined) {
    const prefix = [snapshot.row_key, snapshot.column].filter(Boolean).map(String).join(', ')
    return `${prefix}${prefix ? ': ' : ''}${String(snapshot.raw_value)}`
  }
  return JSON.stringify(snapshot)
}

function snapshotSection(snapshot: Record<string, unknown>): string | null {
  const heading = snapshot.heading ?? snapshot.caption
  return typeof heading === 'string' && heading.trim() ? heading : null
}

const evidenceSideOrder: Record<InterpretationEvidence['side'], number> = { SOURCE: 0, TARGET: 1 }

// Presentation only: CorpusDelta's canonical temporal direction is source -> target, so cited
// evidence always renders SOURCE first, then TARGET. Within a side, order by the earliest page,
// then document item reference, then id so the layout is deterministic regardless of citation order.
function canonicalEvidenceOrder(items: InterpretationEvidence[]): InterpretationEvidence[] {
  const firstPage = (evidence: InterpretationEvidence) => (evidence.page_numbers.length ? Math.min(...evidence.page_numbers) : Number.POSITIVE_INFINITY)
  return [...items].sort(
    (left, right) =>
      evidenceSideOrder[left.side] - evidenceSideOrder[right.side] ||
      firstPage(left) - firstPage(right) ||
      (left.doc_item_refs[0] ?? '').localeCompare(right.doc_item_refs[0] ?? '') ||
      left.id.localeCompare(right.id),
  )
}

function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : pluralForm}`
}

function PacketClaim({ claim, packet, sides, scope }: { claim: InterpretationClaim; packet: InterpretationPacket; sides: SideDocuments; scope: string }) {
  const evidenceById = useMemo(() => new Map(packet.evidence.map((evidence) => [evidence.id, evidence])), [packet.evidence])
  const citedEvidence = canonicalEvidenceOrder(claim.evidence_ids.flatMap((id) => (evidenceById.get(id) ? [evidenceById.get(id)!] : [])))
  return (
    <li className="border-t border-border pt-3 first:border-t-0 first:pt-0">
      <p className="text-xs text-muted">
        {claim.confidence} confidence
        {claim.numeric_fact_ids.length > 0 && `, ${plural(claim.numeric_fact_ids.length, 'numeric fact')}`}
      </p>
      <p className="measure mt-1 text-sm leading-6">{claim.statement}</p>
      {claim.caveat && <p className="measure mt-1 text-xs text-modified">Caveat: {claim.caveat}</p>}
      {citedEvidence.length > 0 && (
        <EvidenceList className="mt-2">
          {citedEvidence.map((evidence, index) => {
            const document = sides[evidence.side]
            return (
              <EvidenceReference
                excerpt={snapshotText(evidence.snapshot)}
                index={index + 1}
                key={evidence.id}
                meta={{ side: evidence.side, title: document?.title, year: document?.year, pages: evidence.page_numbers, section: snapshotSection(evidence.snapshot) }}
                scope={scope}
              />
            )
          })}
        </EvidenceList>
      )}
    </li>
  )
}

function ContradictionList({ contradictions }: { contradictions: InterpretationContradiction[] }) {
  const visible = contradictions.filter((item) => item.classification !== 'NONE')
  if (visible.length === 0) return null
  return (
    <div className="mt-5">
      <h4 className="text-base font-medium">Apparent tensions</h4>
      <ul className="mt-2 grid gap-2">
        {visible.map((item, index) => (
          <li className="border-l-2 border-modified pl-3" key={`${item.classification}-${index}`}>
            <p className="text-xs text-muted">
              {readable(item.classification)}, {item.confidence} confidence
            </p>
            <p className="measure mt-0.5 text-sm leading-6">{item.statement}</p>
            {item.caveat && <p className="measure mt-0.5 text-xs text-muted">{item.caveat}</p>}
          </li>
        ))}
      </ul>
    </div>
  )
}

function GenerationProgress({ status }: { status: InterpretationStatusResponse }) {
  const generation = status.candidate ?? status.current
  if (!generation) return null
  const progress = generation.packet_progress
  const percent = progress.total > 0 ? Math.round((progress.ready / progress.total) * 100) : 0
  return (
    <div className="mt-3 max-w-md text-xs text-muted">
      <p>
        {readable(generation.status)}
        {generation.processing_phase ? `, ${readable(generation.processing_phase).toLowerCase()}` : ''}. {progress.ready} of {progress.total} packets ready.
      </p>
      {progress.total > 0 && (
        <div aria-label="Packets ready" aria-valuemax={100} aria-valuemin={0} aria-valuenow={percent} className="mt-1.5 h-1 w-full bg-border" role="progressbar">
          <div className="h-full bg-graphite transition-[width] duration-200" style={{ width: `${percent}%` }} />
        </div>
      )}
      {generation.error_message && (
        <div className="mt-3">
          <p className="text-sm text-modified">The model output could not be fully validated. Deterministic findings and evidence remain available above.</p>
          <Disclosure className="mt-2" summary="Technical details" technical>
            <CodeBlock>{generation.error_message}</CodeBlock>
          </Disclosure>
        </div>
      )}
    </div>
  )
}

function SynthesisCoverage({ result }: { result: InterpretationResultResponse }) {
  const coverage = result.synthesis.coverage
  const bounded = coverage.synthesis_scope === 'BOUNDED' || coverage.packets_omitted > 0
  const offered = coverage.observations_offered ?? null
  const available = coverage.observations_available ?? null
  const grouped = result.grounded_observations.length
  return (
    <div className="mt-5 text-xs text-muted">
      {bounded && (
        <p className="measure text-sm text-modified">
          Bounded synthesis: the grouping model was offered {coverage.packets_included} of {coverage.packets_available} validated packets
          {offered !== null && available !== null ? `, ${offered} of ${available} validated observations` : ''}. Omitted Level 1 authority was not synthesized and remains in the evidence views below.
        </p>
      )}
      <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
        <div className="flex gap-1.5"><dt>Packets used</dt><dd className="font-mono tabular-nums text-graphite">{coverage.packets_included}/{coverage.packets_available}</dd></div>
        <div className="flex gap-1.5"><dt>Packets omitted</dt><dd className="font-mono tabular-nums text-graphite">{coverage.packets_omitted + coverage.upstream_omitted_packet_count}</dd></div>
        {offered !== null && (
          <div className="flex gap-1.5"><dt>Observations grouped</dt><dd className="font-mono tabular-nums text-graphite">{grouped}/{offered}{available !== null && available !== offered ? ` of ${available}` : ''}</dd></div>
        )}
        <div className="flex gap-1.5"><dt>Completed</dt><dd className="text-graphite">{formatDate(result.completed_at)}</dd></div>
      </dl>
    </div>
  )
}

function Synthesis({ result }: { result: InterpretationResultResponse }) {
  const synthesis = result.synthesis
  const observationsById = new Map(result.grounded_observations.map((observation) => [observation.observation_id, observation]))
  const groundedThemes = synthesis.major_themes.filter((theme): theme is Level2GroundedTheme => typeof theme !== 'string')
  const legacyThemes = synthesis.major_themes.filter((theme): theme is string => typeof theme === 'string')
  const grounded = synthesis.schema_version >= 2
  return (
    <div className="mt-2 border-l-[3px] border-ai pl-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3 className="text-lg font-semibold">{synthesis.headline ?? 'Validated findings grouped by theme'}</h3>
        {synthesis.overall_assessment && <Tag tone={assessmentTone(synthesis.overall_assessment)}>{readable(synthesis.overall_assessment)}</Tag>}
      </div>
      {grounded && <p className="measure mt-1 text-xs text-muted">Theme titles are grouping labels. Every statement below is a validated Level 1 observation resolved from stored evidence.</p>}

      {legacyThemes.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
          {legacyThemes.map((theme) => (
            <li key={theme}>{theme}</li>
          ))}
        </ul>
      )}

      {groundedThemes.map((theme, themeIndex) => (
        <section className="mt-5" key={`${theme.title}-${themeIndex}`}>
          <h4 className="text-base font-medium">{theme.title}</h4>
          <ol className="mt-2 grid gap-3">
            {theme.observation_ids.map((observationId) => {
              const observation = observationsById.get(observationId)
              if (!observation) return null
              return (
                <li className="border-t border-border pt-3 first:border-t-0 first:pt-0" key={observationId}>
                  <p className="text-xs text-muted">
                    {readable(observation.kind)}, {observation.confidence} confidence, {plural(observation.evidence_reference_count, 'evidence reference')}
                    {observation.numeric_reference_count > 0 && `, ${plural(observation.numeric_reference_count, 'numeric reference')}`}
                  </p>
                  <p className="measure mt-1 text-sm leading-6">{observation.statement}</p>
                  {observation.contradiction_classification && <p className="mt-1 text-xs text-uncertain">Classification: {readable(observation.contradiction_classification)}</p>}
                  {observation.caveat && <p className="measure mt-1 text-xs text-modified">Caveat: {observation.caveat}</p>}
                  <Disclosure className="mt-1" summary="Observation details" technical>
                    <p className="break-all font-mono text-xs text-muted">
                      {observation.packet_key} {observation.observation_id}
                    </p>
                  </Disclosure>
                </li>
              )
            })}
          </ol>
        </section>
      ))}

      {synthesis.claims.length > 0 && (
        <section className="mt-5">
          <h4 className="text-base font-medium">Grounded findings</h4>
          <ol className="mt-2 grid gap-3">
            {synthesis.claims.map((claim, index) => (
              <li className="border-t border-border pt-3 first:border-t-0 first:pt-0" key={`${claim.statement}-${index}`}>
                <p className="text-xs text-muted">
                  {claim.confidence} confidence, {plural(claim.evidence_ids.length, 'evidence reference')}
                  {claim.numeric_fact_ids.length > 0 && `, ${plural(claim.numeric_fact_ids.length, 'numeric fact')}`}
                </p>
                <p className="measure mt-1 text-sm leading-6">{claim.statement}</p>
                {claim.caveat && <p className="measure mt-1 text-xs text-modified">Caveat: {claim.caveat}</p>}
              </li>
            ))}
          </ol>
        </section>
      )}

      <ContradictionList contradictions={synthesis.contradictions} />

      {(synthesis.uncertainties.length > 0 || synthesis.limitations.length > 0) && (
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          {synthesis.uncertainties.length > 0 && (
            <div>
              <h4 className="text-base font-medium">Uncertainties</h4>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-muted">
                {synthesis.uncertainties.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
          {synthesis.limitations.length > 0 && (
            <div>
              <h4 className="text-base font-medium">Limitations</h4>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-muted">
                {synthesis.limitations.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}

      <SynthesisCoverage result={result} />
    </div>
  )
}

function PacketDetails({ packet, sides }: { packet: InterpretationPacket; sides: SideDocuments }) {
  const result = packet.result
  return (
    <Disclosure
      className="py-3"
      summary={
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-mono text-xs font-normal text-muted">Packet {packet.sequence}</span>
          <span>{result.headline}</span>
          <Tag>{readable(result.materiality)}</Tag>
          <Tag tone={assessmentTone(result.assessment)}>{readable(result.assessment)}</Tag>
        </span>
      }
    >
      <p className="text-xs text-muted">{readable(packet.packet_type)}</p>
      <ol className="mt-2 grid gap-3">
        {result.claims.map((claim, index) => (
          <PacketClaim claim={claim} key={`${claim.statement}-${index}`} packet={packet} scope={`packet-${packet.id}-claim-${index}`} sides={sides} />
        ))}
      </ol>
      <ContradictionList contradictions={result.contradictions} />
      {result.uncertainties.length > 0 && <p className="measure mt-3 text-xs text-uncertain">Uncertainty: {result.uncertainties.join('; ')}</p>}
      {result.limitations.length > 0 && <p className="measure mt-2 text-xs text-muted">Limitations: {result.limitations.join('; ')}</p>}
    </Disclosure>
  )
}

function PacketBrowser({ packets, sides, onPage }: { packets: InterpretationPacketList; sides: SideDocuments; onPage: (offset: number) => void }) {
  if (packets.total === 0) return null
  const start = packets.offset + 1
  const end = Math.min(packets.offset + packets.items.length, packets.total)
  return (
    <div className="mt-8">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h3 className="text-base font-semibold">Level 1 evidence views</h3>
        <p className="font-mono text-xs tabular-nums text-muted">
          {start}–{end} of {packets.total}
        </p>
      </div>
      <p className="measure mt-1 text-xs text-muted">Validated packet interpretations with the source and target evidence each claim cites.</p>
      <div className="mt-2 divide-y divide-border border-t border-border">
        {packets.items.map((packet) => (
          <PacketDetails key={packet.id} packet={packet} sides={sides} />
        ))}
      </div>
      <Pagination className="mt-3" label="Packet pages" onPage={(page) => onPage(page * packets.limit)} page={Math.floor(packets.offset / packets.limit)} pageCount={Math.ceil(packets.total / packets.limit)} />
    </div>
  )
}

export function AIInterpretation({ comparison, documents }: { comparison: Comparison; documents: DocumentSummary[] }) {
  const [status, setStatus] = useState<InterpretationStatusResponse | null>(null)
  const [result, setResult] = useState<InterpretationResultResponse | null>(null)
  const [packets, setPackets] = useState<InterpretationPacketList | null>(null)
  const [loading, setLoading] = useState(true)
  const [action, setAction] = useState<'generate' | 'retry' | 'reinterpret' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const sides: SideDocuments = {
    SOURCE: documents.find((document) => document.id === comparison.source_document_id),
    TARGET: documents.find((document) => document.id === comparison.target_document_id),
  }

  const load = useCallback(
    async (offset = 0) => {
      const nextStatus = await getInterpretationStatus(comparison.id)
      setStatus(nextStatus)
      if (nextStatus.current?.status === 'READY') {
        const [nextResult, nextPackets] = await Promise.all([getInterpretation(comparison.id), getInterpretationPackets(comparison.id, offset, packetPageSize)])
        setResult(nextResult)
        setPackets(nextPackets)
      } else {
        setResult(null)
        setPackets(null)
      }
      return nextStatus
    },
    [comparison.id],
  )

  useEffect(() => {
    setStatus(null)
    setResult(null)
    setPackets(null)
    setError(null)
    setLoading(true)
    void load()
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Could not load the interpretation.'))
      .finally(() => setLoading(false))
  }, [load])

  const candidateActive = status?.candidate?.status === 'PENDING' || status?.candidate?.status === 'PROCESSING'

  useEffect(() => {
    if (!candidateActive) return
    const timer = window.setInterval(() => {
      void load(packets?.offset ?? 0).catch((reason) => {
        setError(reason instanceof Error ? reason.message : 'Could not refresh the interpretation.')
      })
    }, 2500)
    return () => window.clearInterval(timer)
  }, [candidateActive, load, packets?.offset])

  async function runAction(kind: 'generate' | 'retry' | 'reinterpret') {
    setAction(kind)
    setError(null)
    try {
      if (kind === 'retry') await retryInterpretation(comparison.id)
      else await createInterpretation(comparison.id, kind === 'reinterpret')
      await load(0)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The interpretation request failed.')
      await load(0).catch(() => undefined)
    } finally {
      setAction(null)
    }
  }

  async function changePacketPage(offset: number) {
    setError(null)
    try {
      setPackets(await getInterpretationPackets(comparison.id, offset, packetPageSize))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load interpretation packets.')
    }
  }

  const failedCandidate = status?.candidate?.status === 'FAILED' ? status.candidate : null
  const currentness = result?.currentness ?? status?.currentness ?? null

  return (
    <Section
      aside={
        <div className="flex flex-wrap gap-2">
          {!loading && !status?.current && !candidateActive && !failedCandidate && (
            <Button disabled={action !== null} onClick={() => void runAction('generate')} variant="primary">
              {action === 'generate' ? 'Starting…' : 'Generate interpretation'}
            </Button>
          )}
          {failedCandidate && !candidateActive && (
            <Button disabled={action !== null} onClick={() => void runAction('retry')}>
              {action === 'retry' ? 'Retrying…' : 'Retry interpretation'}
            </Button>
          )}
          {status?.current?.status === 'READY' && !candidateActive && (
            <Button disabled={action !== null} onClick={() => void runAction('reinterpret')}>
              {action === 'reinterpret' ? 'Starting…' : 'Reinterpret'}
            </Button>
          )}
        </div>
      }
      description="Optional. The configured local model only groups validated deterministic findings into themes. Parsing, matching, calculations, and evidence stay with CorpusDelta, and the findings above remain the authority."
      id="interpretation"
      tone="secondary"
      title={
        <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
          Interpretation
          <Tag tone="ai">Model output</Tag>
          {currentness && <Tag tone={currentnessTone(currentness)}>{currentness === 'UNKNOWN' ? 'Currentness unknown' : readable(currentness)}</Tag>}
        </span>
      }
    >
      {loading && <StateMessage kind="loading">Checking interpretation status…</StateMessage>}
      {error && <StateMessage kind="error">{error}</StateMessage>}
      {!loading && !status?.current && !candidateActive && !failedCandidate && !error && <StateMessage kind="empty">No interpretation has been generated for this comparison.</StateMessage>}

      {status && <GenerationProgress status={status} />}

      {failedCandidate && status?.current?.status === 'READY' && <p className="measure mt-3 text-xs text-modified">The replacement analysis failed. The previous validated interpretation remains available and unchanged.</p>}
      {currentness === 'STALE' && <p className="measure mt-3 text-xs text-modified">This result was produced from an older deterministic or analysis configuration. Reinterpret to replace it.</p>}
      {currentness === 'UNKNOWN' && status?.current && <p className="measure mt-3 text-xs text-muted">Model currentness cannot be confirmed right now. The stored validated result remains readable.</p>}

      {result && <Synthesis result={result} />}
      {packets && <PacketBrowser onPage={(offset) => void changePacketPage(offset)} packets={packets} sides={sides} />}

      {result && (
        <Disclosure className="mt-6" summary="Analysis provenance" technical>
          <dl className="grid gap-x-6 gap-y-1 text-xs text-muted sm:grid-cols-2 lg:grid-cols-3">
            <div className="flex gap-1.5"><dt>Model</dt><dd className="font-mono text-graphite">{result.provenance.canonical_model ?? result.provenance.requested_model}</dd></div>
            <div className="flex gap-1.5"><dt>Thinking</dt><dd className="font-mono text-graphite">{result.provenance.thinking_level}</dd></div>
            <div className="flex gap-1.5"><dt>Temperature</dt><dd className="font-mono text-graphite">{result.provenance.temperature}</dd></div>
            <div className="flex gap-1.5"><dt>Prompt contract</dt><dd className="font-mono text-graphite">v{result.provenance.prompt_contract_version}</dd></div>
            <div className="flex gap-1.5"><dt>Output schema</dt><dd className="font-mono text-graphite">v{result.provenance.output_schema_version}</dd></div>
            <div className="flex gap-1.5"><dt>Packet format</dt><dd className="font-mono text-graphite">v{result.provenance.packet_format_version}</dd></div>
          </dl>
        </Disclosure>
      )}
    </Section>
  )
}
