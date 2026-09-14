import { useCallback, useEffect, useMemo, useState } from 'react'
import type { Comparison } from '../api/comparisons'
import type { DocumentSummary } from '../api/documents'
import {
  createInterpretation,
  getInterpretation,
  getInterpretationPackets,
  getInterpretationStatus,
  retryInterpretation,
  type InterpretationAssessment,
  type InterpretationClaim,
  type InterpretationContradiction,
  type InterpretationCurrentness,
  type InterpretationEvidence,
  type InterpretationPacket,
  type InterpretationPacketList,
  type InterpretationResultResponse,
  type InterpretationStatusResponse,
  type Level2GroundedTheme,
} from '../api/interpretations'

const packetPageSize = 6

function assessmentClasses(assessment: InterpretationAssessment): string {
  switch (assessment) {
    case 'IMPROVEMENT':
      return 'border-emerald-700/70 bg-emerald-950/50 text-emerald-200'
    case 'REGRESSION':
      return 'border-rose-700/70 bg-rose-950/50 text-rose-200'
    case 'MIXED':
      return 'border-amber-700/70 bg-amber-950/50 text-amber-200'
    case 'NEUTRAL':
      return 'border-slate-600 bg-slate-900 text-slate-200'
    case 'UNCERTAIN':
      return 'border-violet-700/70 bg-violet-950/50 text-violet-200'
  }
}

function currentnessClasses(currentness: InterpretationCurrentness): string {
  switch (currentness) {
    case 'CURRENT':
      return 'border-emerald-700/70 bg-emerald-950/50 text-emerald-200'
    case 'STALE':
      return 'border-amber-700/70 bg-amber-950/50 text-amber-200'
    case 'UNKNOWN':
      return 'border-slate-600 bg-slate-900 text-slate-300'
  }
}

function prettyLabel(value: string): string {
  return value.toLowerCase().replaceAll('_', ' ').replace(/^./, (letter) => letter.toUpperCase())
}

function formatDate(value: string | null): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function snapshotText(snapshot: Record<string, unknown>): string {
  if (typeof snapshot.text_excerpt === 'string') return snapshot.text_excerpt
  if (snapshot.raw_value !== undefined) {
    const row = snapshot.row_key ?? ''
    const column = snapshot.column ?? ''
    const prefix = [row, column].filter(Boolean).map(String).join(' · ')
    return `${prefix}${prefix ? ': ' : ''}${String(snapshot.raw_value)}`
  }
  return JSON.stringify(snapshot)
}

function evidenceLabel(evidence: InterpretationEvidence): string {
  const pages = evidence.page_numbers.length ? `p. ${evidence.page_numbers.join(', ')}` : 'page —'
  return `${evidence.side} · ${pages}`
}

const evidenceSideOrder: Record<InterpretationEvidence['side'], number> = { SOURCE: 0, TARGET: 1 }

// Presentation only: CorpusDelta's canonical temporal direction is source -> target, so cited
// evidence always renders SOURCE first, then TARGET. Within a side, order by the earliest page,
// then document item reference, then id so the layout is deterministic regardless of citation order.
function canonicalEvidenceOrder(items: InterpretationEvidence[]): InterpretationEvidence[] {
  const firstPage = (evidence: InterpretationEvidence) =>
    evidence.page_numbers.length ? Math.min(...evidence.page_numbers) : Number.POSITIVE_INFINITY
  return [...items].sort(
    (left, right) =>
      evidenceSideOrder[left.side] - evidenceSideOrder[right.side] ||
      firstPage(left) - firstPage(right) ||
      (left.doc_item_refs[0] ?? '').localeCompare(right.doc_item_refs[0] ?? '') ||
      left.id.localeCompare(right.id),
  )
}

function CitationEvidence({ evidence }: { evidence: InterpretationEvidence }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2">
      <p className="text-[11px] font-medium uppercase tracking-wide text-cyan-300">{evidenceLabel(evidence)}</p>
      <p className="mt-1 whitespace-pre-wrap text-xs leading-5 text-slate-300">{snapshotText(evidence.snapshot)}</p>
    </div>
  )
}

function PacketClaim({ claim, packet }: { claim: InterpretationClaim; packet: InterpretationPacket }) {
  const evidenceById = useMemo(
    () => new Map(packet.evidence.map((evidence) => [evidence.id, evidence])),
    [packet.evidence],
  )
  const citedEvidence = canonicalEvidenceOrder(
    claim.evidence_ids.flatMap((id) => {
      const evidence = evidenceById.get(id)
      return evidence ? [evidence] : []
    }),
  )

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/55 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-white">{claim.confidence} confidence</span>
        {claim.numeric_fact_ids.length > 0 && (
          <span className="rounded-full border border-cyan-900 bg-cyan-950/40 px-2 py-0.5 text-[11px] text-cyan-200">
            {claim.numeric_fact_ids.length} numeric fact{claim.numeric_fact_ids.length === 1 ? '' : 's'}
          </span>
        )}
      </div>
      <p className="mt-2 text-sm leading-6 text-slate-200">{claim.statement}</p>
      {claim.caveat && <p className="mt-2 text-xs leading-5 text-amber-200">Caveat: {claim.caveat}</p>}
      {citedEvidence.length > 0 && (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {citedEvidence.map((evidence) => <CitationEvidence key={evidence.id} evidence={evidence} />)}
        </div>
      )}
    </div>
  )
}

function ContradictionList({ contradictions }: { contradictions: InterpretationContradiction[] }) {
  const visible = contradictions.filter((item) => item.classification !== 'NONE')
  if (visible.length === 0) return null
  return (
    <div className="mt-4">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-amber-300">Apparent tensions</p>
      <div className="mt-2 grid gap-2">
        {visible.map((item, index) => (
          <div className="rounded-lg border border-amber-900/70 bg-amber-950/20 p-3" key={`${item.classification}-${index}`}>
            <p className="text-xs font-medium text-amber-200">{prettyLabel(item.classification)} · {item.confidence}</p>
            <p className="mt-1 text-sm leading-6 text-slate-300">{item.statement}</p>
            {item.caveat && <p className="mt-1 text-xs text-slate-400">{item.caveat}</p>}
          </div>
        ))}
      </div>
    </div>
  )
}

function GenerationProgress({ status }: { status: InterpretationStatusResponse }) {
  const generation = status.candidate ?? status.current
  if (!generation) return null
  const progress = generation.packet_progress
  return (
    <div className="mt-3 rounded-lg border border-slate-800 bg-slate-950/50 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-medium text-slate-200">
          {generation.status}{generation.processing_phase ? ` · ${prettyLabel(generation.processing_phase)}` : ''}
        </span>
        <span className="text-slate-400">
          {progress.ready}/{progress.total} packets ready
        </span>
      </div>
      {progress.total > 0 && (
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-800">
          <div
            className="h-full rounded-full bg-cyan-300 transition-[width]"
            style={{ width: `${Math.round((progress.ready / progress.total) * 100)}%` }}
          />
        </div>
      )}
      {generation.error_message && <div className="mt-3 rounded-lg border border-amber-900/70 bg-amber-950/20 p-3"><p className="text-sm text-amber-100">AI analysis could not be fully validated. Deterministic findings and evidence remain available.</p><details className="mt-2"><summary className="cursor-pointer text-xs text-slate-400">Technical details</summary><p className="mt-2 whitespace-pre-wrap font-mono text-xs text-rose-200">{generation.error_message}</p></details></div>}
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
    <>
      {bounded && (
        <div className="mt-5 rounded-lg border border-amber-900/70 bg-amber-950/20 p-3 text-xs leading-5 text-amber-100">
          <p className="font-medium">Bounded synthesis</p>
          <p className="mt-1 text-amber-200/90">
            The grouping model was offered {coverage.packets_included} of {coverage.packets_available} validated packets
            {offered !== null && available !== null ? ` (${offered} of ${available} validated observations)` : ''}.
            Omitted Level 1 authority was not synthesized; it remains available in the Level 1 evidence views below.
          </p>
        </div>
      )}
      <div className="mt-5 grid gap-2 rounded-lg border border-slate-800 bg-slate-900/40 p-3 text-xs text-slate-400 sm:grid-cols-2 lg:grid-cols-4">
        <p><span className="text-slate-200">Packets used:</span> {coverage.packets_included}/{coverage.packets_available}</p>
        <p><span className="text-slate-200">Packets omitted:</span> {coverage.packets_omitted + coverage.upstream_omitted_packet_count}</p>
        {offered !== null && (
          <p><span className="text-slate-200">Observations grouped:</span> {grouped}/{offered}{available !== null && available !== offered ? ` of ${available} validated` : ''}</p>
        )}
        <p><span className="text-slate-200">Completed:</span> {formatDate(result.completed_at)}</p>
      </div>
    </>
  )
}

function Synthesis({ result }: { result: InterpretationResultResponse }) {
  const synthesis = result.synthesis
  const observationsById = new Map(
    result.grounded_observations.map((observation) => [observation.observation_id, observation]),
  )
  const groundedThemes = synthesis.major_themes.filter(
    (theme): theme is Level2GroundedTheme => typeof theme !== 'string',
  )
  const legacyThemes = synthesis.major_themes.filter((theme): theme is string => typeof theme === 'string')
  const grounded = synthesis.schema_version >= 2
  return (
    <div className="mt-5 rounded-xl border border-cyan-900/70 bg-slate-950/65 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">Comparison synthesis</p>
          <h4 className="mt-2 text-lg font-semibold text-white">
            {synthesis.headline ?? 'Validated findings grouped by theme'}
          </h4>
          {grounded && (
            <p className="mt-1 text-xs text-slate-500">
              Theme titles are grouping labels. Every statement below is a validated Level 1 observation resolved from stored evidence.
            </p>
          )}
        </div>
        {synthesis.overall_assessment && (
          <span className={`rounded-full border px-3 py-1 text-xs font-medium ${assessmentClasses(synthesis.overall_assessment)}`}>
            {prettyLabel(synthesis.overall_assessment)}
          </span>
        )}
      </div>

      {legacyThemes.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {legacyThemes.map((theme) => (
            <span className="rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-xs text-slate-300" key={theme}>
              {theme}
            </span>
          ))}
        </div>
      )}

      {groundedThemes.length > 0 && (
        <div className="mt-5 grid gap-4">
          {groundedThemes.map((theme, themeIndex) => (
            <section
              className="rounded-lg border border-slate-800 bg-slate-900/45 p-4"
              key={`${theme.title}-${themeIndex}`}
            >
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-300">Major theme</p>
              <h5 className="mt-1 font-medium text-white">{theme.title}</h5>
              <div className="mt-3 grid gap-3">
                {theme.observation_ids.map((observationId) => {
                  const observation = observationsById.get(observationId)
                  if (!observation) {
                    return null
                  }
                  return (
                    <div className="rounded-lg border border-slate-800 bg-slate-950/55 p-3" key={observationId}>
                      <div className="flex flex-wrap gap-2 text-[11px] text-slate-400">
                        <span>{prettyLabel(observation.kind)}</span>
                        <span>·</span>
                        <span>{observation.confidence} confidence</span>
                        <span>·</span>
                        <span>{observation.evidence_reference_count} evidence ref{observation.evidence_reference_count === 1 ? '' : 's'}</span>
                        {observation.numeric_reference_count > 0 && <><span>·</span><span>{observation.numeric_reference_count} numeric ref{observation.numeric_reference_count === 1 ? '' : 's'}</span></>}
                      </div>
                      <p className="mt-2 text-sm leading-6 text-slate-200">{observation.statement}</p>
                      {observation.contradiction_classification && (
                        <p className="mt-2 text-xs text-violet-200">Classification: {prettyLabel(observation.contradiction_classification)}</p>
                      )}
                      {observation.caveat && <p className="mt-2 text-xs text-amber-200">Caveat: {observation.caveat}</p>}
                      <details className="mt-2 text-xs text-slate-500">
                        <summary className="cursor-pointer">Observation details</summary>
                        <p className="mt-1 font-mono">{observation.packet_key} · {observation.observation_id}</p>
                      </details>
                    </div>
                  )
                })}
              </div>
            </section>
          ))}
        </div>
      )}

      {synthesis.claims.length > 0 && (
        <div className="mt-5">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">Grounded findings</p>
          <div className="mt-2 grid gap-3">
            {synthesis.claims.map((claim, index) => (
              <div className="rounded-lg border border-slate-800 bg-slate-900/55 p-3" key={`${claim.statement}-${index}`}>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                  <span>{claim.confidence} confidence</span>
                  <span>·</span>
                  <span>{claim.evidence_ids.length} evidence ref{claim.evidence_ids.length === 1 ? '' : 's'}</span>
                  {claim.numeric_fact_ids.length > 0 && <><span>·</span><span>{claim.numeric_fact_ids.length} numeric fact{claim.numeric_fact_ids.length === 1 ? '' : 's'}</span></>}
                </div>
                <p className="mt-2 text-sm leading-6 text-slate-200">{claim.statement}</p>
                {claim.caveat && <p className="mt-2 text-xs text-amber-200">Caveat: {claim.caveat}</p>}
              </div>
            ))}
          </div>
        </div>
      )}

      <ContradictionList contradictions={synthesis.contradictions} />

      {(synthesis.uncertainties.length > 0 || synthesis.limitations.length > 0) && (
        <div className="mt-5 grid gap-3 md:grid-cols-2">
          {synthesis.uncertainties.length > 0 && (
            <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-violet-300">Uncertainties</p>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-slate-300">
                {synthesis.uncertainties.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
          {synthesis.limitations.length > 0 && (
            <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-400">Limitations</p>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-slate-300">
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

function PacketDetails({ packet }: { packet: InterpretationPacket }) {
  const result = packet.result
  return (
    <details className="rounded-xl border border-slate-800 bg-slate-950/45 p-4">
      <summary className="cursor-pointer list-none">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-[11px] uppercase tracking-[0.16em] text-slate-500">
              Packet {packet.sequence} · {prettyLabel(packet.packet_type)}
            </p>
            <p className="mt-1 text-sm font-medium text-white">{result.headline}</p>
          </div>
          <div className="flex items-center gap-2">
            <span className="rounded-full border border-slate-700 px-2 py-1 text-[11px] text-slate-300">{prettyLabel(result.materiality)}</span>
            <span className={`rounded-full border px-2 py-1 text-[11px] ${assessmentClasses(result.assessment)}`}>
              {prettyLabel(result.assessment)}
            </span>
          </div>
        </div>
      </summary>

      <div className="mt-4 grid gap-3">
        {result.claims.map((claim, index) => <PacketClaim claim={claim} packet={packet} key={`${claim.statement}-${index}`} />)}
      </div>
      <ContradictionList contradictions={result.contradictions} />
      {result.uncertainties.length > 0 && (
        <p className="mt-3 text-xs leading-5 text-violet-200">Uncertainty: {result.uncertainties.join(' · ')}</p>
      )}
      {result.limitations.length > 0 && (
        <p className="mt-2 text-xs leading-5 text-slate-400">Limitations: {result.limitations.join(' · ')}</p>
      )}
    </details>
  )
}

function PacketBrowser({ packets, onPage }: { packets: InterpretationPacketList; onPage: (offset: number) => void }) {
  if (packets.total === 0) return null
  const start = packets.offset + 1
  const end = Math.min(packets.offset + packets.items.length, packets.total)
  return (
    <div className="mt-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">Level 1 evidence views</p>
          <p className="mt-1 text-xs text-slate-500">Validated packet interpretations with their source evidence.</p>
        </div>
        <p className="text-xs text-slate-400">{start}–{end} of {packets.total}</p>
      </div>
      <div className="mt-3 grid gap-3">
        {packets.items.map((packet) => <PacketDetails key={packet.id} packet={packet} />)}
      </div>
      {packets.total > packets.limit && (
        <div className="mt-3 flex justify-end gap-2">
          <button
            className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 disabled:opacity-40"
            disabled={packets.offset === 0}
            onClick={() => onPage(Math.max(0, packets.offset - packets.limit))}
            type="button"
          >
            Previous
          </button>
          <button
            className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 disabled:opacity-40"
            disabled={packets.offset + packets.limit >= packets.total}
            onClick={() => onPage(packets.offset + packets.limit)}
            type="button"
          >
            Next
          </button>
        </div>
      )}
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

  const source = documents.find((document) => document.id === comparison.source_document_id)
  const target = documents.find((document) => document.id === comparison.target_document_id)

  const load = useCallback(async (offset = 0) => {
    const nextStatus = await getInterpretationStatus(comparison.id)
    setStatus(nextStatus)
    if (nextStatus.current?.status === 'READY') {
      const [nextResult, nextPackets] = await Promise.all([
        getInterpretation(comparison.id),
        getInterpretationPackets(comparison.id, offset, packetPageSize),
      ])
      setResult(nextResult)
      setPackets(nextPackets)
    } else {
      setResult(null)
      setPackets(null)
    }
    return nextStatus
  }, [comparison.id])

  useEffect(() => {
    setStatus(null)
    setResult(null)
    setPackets(null)
    setError(null)
    setLoading(true)
    void load()
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Could not load AI interpretation'))
      .finally(() => setLoading(false))
  }, [load])

  const candidateActive = status?.candidate?.status === 'PENDING' || status?.candidate?.status === 'PROCESSING'

  useEffect(() => {
    if (!candidateActive) return
    const timer = window.setInterval(() => {
      void load(packets?.offset ?? 0).catch((reason) => {
        setError(reason instanceof Error ? reason.message : 'Could not refresh AI interpretation')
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
      setError(reason instanceof Error ? reason.message : 'AI interpretation request failed')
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
      setError(reason instanceof Error ? reason.message : 'Could not load interpretation packets')
    }
  }

  const failedCandidate = status?.candidate?.status === 'FAILED' ? status.candidate : null
  const currentness = result?.currentness ?? status?.currentness ?? null

  return (
    <div className="mt-6 rounded-2xl border border-cyan-950 bg-cyan-950/10 p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-lg font-semibold text-white">AI Interpretation</h3>
            <span className="rounded-full border border-cyan-800 bg-cyan-950/50 px-2 py-0.5 text-[11px] font-medium text-cyan-200">
              Evidence-grounded
            </span>
            {currentness && (
              <span className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${currentnessClasses(currentness)}`}>
                {currentness === 'UNKNOWN' ? 'Currentness unknown' : prettyLabel(currentness)}
              </span>
            )}
          </div>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-400">
            gpt-oss interprets validated deterministic findings only. Parsing, matching, calculations, and evidence remain owned by CorpusDelta.
          </p>
          {(source || target) && (
            <p className="mt-2 text-xs text-slate-500">
              {source ? `${source.title} · ${source.year}` : 'Source'} → {target ? `${target.title} · ${target.year}` : 'Target'}
            </p>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          {!loading && !status?.current && !candidateActive && !failedCandidate && (
            <button
              className="rounded-lg bg-cyan-300 px-4 py-2 text-sm font-medium text-slate-950 disabled:opacity-40"
              disabled={action !== null}
              onClick={() => void runAction('generate')}
              type="button"
            >
              {action === 'generate' ? 'Starting…' : 'Generate interpretation'}
            </button>
          )}
          {failedCandidate && !candidateActive && (
            <button
              className="rounded-lg border border-cyan-700 px-4 py-2 text-sm font-medium text-cyan-200 disabled:opacity-40"
              disabled={action !== null}
              onClick={() => void runAction('retry')}
              type="button"
            >
              {action === 'retry' ? 'Retrying…' : 'Retry analysis'}
            </button>
          )}
          {status?.current?.status === 'READY' && !candidateActive && (
            <button
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-300 disabled:opacity-40"
              disabled={action !== null}
              onClick={() => void runAction('reinterpret')}
              type="button"
            >
              {action === 'reinterpret' ? 'Starting…' : 'Reinterpret'}
            </button>
          )}
        </div>
      </div>

      {loading && <p className="mt-4 text-sm text-slate-400">Loading interpretation status…</p>}
      {error && <p className="mt-4 rounded-lg border border-rose-900/70 bg-rose-950/30 p-3 text-sm text-rose-200">{error}</p>}

      {status && <GenerationProgress status={status} />}

      {failedCandidate && status?.current?.status === 'READY' && (
        <p className="mt-3 text-xs text-amber-200">
          The replacement analysis failed. The previous successful interpretation remains available and unchanged.
        </p>
      )}
      {currentness === 'STALE' && (
        <p className="mt-3 text-xs text-amber-200">
          This result was produced from an older deterministic or analysis configuration. Reinterpret to replace it safely.
        </p>
      )}
      {currentness === 'UNKNOWN' && status?.current && (
        <p className="mt-3 text-xs text-slate-400">
          CorpusDelta cannot confirm model currentness right now; the stored validated result remains readable.
        </p>
      )}

      {result && <Synthesis result={result} />}
      {packets && <PacketBrowser packets={packets} onPage={(offset) => void changePacketPage(offset)} />}

      {result && (
        <details className="mt-4 rounded-lg border border-slate-800 bg-slate-950/40 p-3">
          <summary className="cursor-pointer text-xs font-medium text-slate-400">Analysis provenance</summary>
          <div className="mt-3 grid gap-2 text-xs text-slate-400 sm:grid-cols-2 lg:grid-cols-3">
            <p><span className="text-slate-200">Model:</span> {result.provenance.canonical_model ?? result.provenance.requested_model}</p>
            <p><span className="text-slate-200">Thinking:</span> {result.provenance.thinking_level}</p>
            <p><span className="text-slate-200">Temperature:</span> {result.provenance.temperature}</p>
            <p><span className="text-slate-200">Prompt contract:</span> v{result.provenance.prompt_contract_version}</p>
            <p><span className="text-slate-200">Output schema:</span> v{result.provenance.output_schema_version}</p>
            <p><span className="text-slate-200">Packet format:</span> v{result.provenance.packet_format_version}</p>
          </div>
        </details>
      )}
    </div>
  )
}
