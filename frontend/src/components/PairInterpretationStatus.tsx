import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getInterpretation, getInterpretationStatus, type InterpretationResultResponse, type InterpretationStatusResponse } from '../api/interpretations'
import { Button } from './ui/Button'
import { Tag } from './ui/Tag'
import { type Tone, currentnessTone } from './ui/tone'

function summarize(status: InterpretationStatusResponse | null, unavailable: boolean): { label: string; tone: Tone } {
  if (unavailable) return { label: 'Unavailable', tone: 'neutral' }
  if (!status?.current) return status?.candidate?.status === 'FAILED' ? { label: 'Failed', tone: 'removed' } : { label: 'Not generated', tone: 'neutral' }
  if (status.current.status !== 'READY') return status.current.status === 'FAILED' ? { label: 'Failed', tone: 'removed' } : { label: 'Unavailable', tone: 'neutral' }
  if (status.currentness === 'STALE') return { label: 'Stale', tone: 'modified' }
  return { label: 'Validated', tone: currentnessTone(status.currentness ?? 'UNKNOWN') }
}

/** One stored pairwise interpretation, shown as a quiet row with an optional inspect toggle. */
export function PairInterpretationStatus({ comparisonId, years }: { comparisonId: string; years: string }) {
  const [status, setStatus] = useState<InterpretationStatusResponse | null>(null)
  const [result, setResult] = useState<InterpretationResultResponse | null>(null)
  const [expanded, setExpanded] = useState(false)
  const [unavailable, setUnavailable] = useState(false)

  useEffect(() => {
    setStatus(null)
    setResult(null)
    setUnavailable(false)
    void getInterpretationStatus(comparisonId)
      .then(async (next) => {
        setStatus(next)
        if (next.current?.status === 'READY') setResult(await getInterpretation(comparisonId))
      })
      .catch(() => setUnavailable(true))
  }, [comparisonId])

  const { label, tone } = summarize(status, unavailable)
  const panelId = `interpretation-${comparisonId}`
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-mono text-sm tabular-nums">{years}</span>
          <Tag tone={tone}>{label}</Tag>
        </div>
        <div className="flex items-center gap-3">
          <Link className="text-sm font-medium text-accent hover:underline" to={`/compare/${comparisonId}`}>
            Open comparison
          </Link>
          {result && (
            <Button aria-controls={panelId} aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} size="sm" variant="quiet">
              {expanded ? 'Hide' : 'Inspect'}
            </Button>
          )}
        </div>
      </div>
      {expanded && result && (
        <div className="mt-3 border-l-[3px] border-ai pl-4" id={panelId}>
          <p className="font-medium">{result.synthesis.headline ?? 'Validated findings grouped by theme'}</p>
          <p className="mt-0.5 text-xs text-muted">
            {result.packet_count} packets, stored validated result
          </p>
          <ol className="mt-2 grid gap-2">
            {result.synthesis.claims.slice(0, 3).map((claim, index) => (
              <li className="measure text-sm leading-6" key={`${claim.statement}-${index}`}>
                {claim.statement}
              </li>
            ))}
          </ol>
        </div>
      )}
    </li>
  )
}
