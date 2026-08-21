import { useEffect, useState } from 'react'
import { getInterpretation, getInterpretationStatus, type InterpretationResultResponse, type InterpretationStatusResponse } from '../api/interpretations'

function label(status: InterpretationStatusResponse | null): string {
  if (!status?.current) return status?.candidate?.status === 'FAILED' ? 'Failed' : 'Not generated'
  if (status.current.status !== 'READY') return status.current.status === 'FAILED' ? 'Failed' : 'Unavailable'
  return status.currentness === 'STALE' ? 'Stale' : 'Validated interpretation available'
}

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

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/45 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-[0.15em] text-slate-500">Pairwise AI · {years}</p>
          <p className="mt-1 text-sm text-slate-200">{unavailable ? 'Unavailable' : label(status)}</p>
        </div>
        {result && <button className="text-xs font-medium text-cyan-300" onClick={() => setExpanded((value) => !value)}>{expanded ? 'Hide' : 'Inspect'}</button>}
      </div>
      {expanded && result && (
        <div className="mt-4 border-t border-slate-800 pt-4">
          <p className="font-medium text-white">{result.synthesis.headline}</p>
          <p className="mt-1 text-xs text-slate-400">{result.currentness} · validated stored result · {result.packet_count} packets</p>
          <div className="mt-3 grid gap-2">
            {result.synthesis.claims.slice(0, 3).map((claim, index) => (
              <p className="rounded-lg bg-slate-900 p-3 text-xs leading-5 text-slate-300" key={`${claim.statement}-${index}`}>{claim.statement}</p>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
