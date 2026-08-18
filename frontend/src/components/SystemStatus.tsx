import { useEffect, useState } from 'react'
import { getHealth, getReadiness } from '../api/health'

type Liveness = 'checking' | 'online' | 'unreachable'
type Readiness = 'checking' | 'ready' | 'database unavailable'

function StatusRow({ label, value, healthy }: { label: string; value: string; healthy: boolean }) {
  return (
    <div className="flex items-center justify-between gap-8 border-b border-slate-700 py-4 last:border-0">
      <span className="text-slate-400">{label}</span>
      <span className="flex items-center gap-2 font-mono text-sm text-slate-100">
        <span className={`h-2 w-2 rounded-full ${healthy ? 'bg-emerald-400' : 'bg-amber-400'}`} />
        {value}
      </span>
    </div>
  )
}

export function SystemStatus() {
  const [liveness, setLiveness] = useState<Liveness>('checking')
  const [readiness, setReadiness] = useState<Readiness>('checking')

  useEffect(() => {
    let active = true
    void getHealth()
      .then(() => active && setLiveness('online'))
      .catch(() => active && setLiveness('unreachable'))
    void getReadiness()
      .then(() => active && setReadiness('ready'))
      .catch(() => active && setReadiness('database unavailable'))
    return () => {
      active = false
    }
  }, [])

  return (
    <section className="mt-12 max-w-xl rounded-2xl border border-slate-700 bg-slate-900/70 p-6 shadow-2xl shadow-cyan-950/20">
      <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">System status</h2>
      <div className="mt-3">
        <StatusRow label="API liveness" value={liveness} healthy={liveness === 'online'} />
        <StatusRow
          label="Application readiness"
          value={readiness}
          healthy={readiness === 'ready'}
        />
      </div>
    </section>
  )
}

