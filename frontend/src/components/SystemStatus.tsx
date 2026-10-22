import { useEffect, useState } from 'react'
import { getHealth, getReadiness } from '../api/health'
import { Mark } from './ui/Tag'

type Liveness = 'checking' | 'online' | 'unreachable'
type Readiness = 'checking' | 'ready' | 'database unavailable'

function StatusRow({ label, value, healthy }: { label: string; value: string; healthy: boolean }) {
  return (
    <div className="flex items-center justify-between gap-8 border-b border-border py-2 last:border-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="flex items-center gap-2 font-mono text-xs text-graphite">
        <Mark tone={healthy ? 'added' : 'modified'} />
        {value}
      </dd>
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
    <dl className="max-w-md">
      <StatusRow healthy={liveness === 'online'} label="API" value={liveness} />
      <StatusRow healthy={readiness === 'ready'} label="Database" value={readiness} />
    </dl>
  )
}
