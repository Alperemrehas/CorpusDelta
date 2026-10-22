import { useEffect, useState } from 'react'
import { getHealth, getReadiness } from '../api/health'
import { Mark } from './ui/Tag'
import type { Tone } from './ui/tone'

type State = 'checking' | 'ready' | 'limited' | 'offline'

const presentation: Record<State, { tone: Tone; label: string }> = {
  checking: { tone: 'neutral', label: 'Checking services' },
  ready: { tone: 'added', label: 'Services ready' },
  limited: { tone: 'modified', label: 'Database unavailable' },
  offline: { tone: 'removed', label: 'API offline' },
}

export function CompactSystemStatus({ className = '', dark = false }: { className?: string; dark?: boolean }) {
  const [state, setState] = useState<State>('checking')
  useEffect(() => {
    let active = true
    void Promise.allSettled([getHealth(), getReadiness()]).then(([health, ready]) => {
      if (active) setState(health.status === 'rejected' ? 'offline' : ready.status === 'fulfilled' ? 'ready' : 'limited')
    })
    return () => {
      active = false
    }
  }, [])
  const { tone, label } = presentation[state]
  return (
    <span className={`flex shrink-0 items-center gap-2 text-xs ${dark ? 'text-sidebar-text' : 'text-muted'} ${className}`} role="status" title="API and database readiness">
      <Mark tone={tone} />
      {label}
    </span>
  )
}
