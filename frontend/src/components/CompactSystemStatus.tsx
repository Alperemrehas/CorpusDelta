import { useEffect, useState } from 'react'
import { getHealth, getReadiness } from '../api/health'

export function CompactSystemStatus() {
  const [state, setState] = useState<'checking' | 'ready' | 'limited' | 'offline'>('checking')
  useEffect(() => { let active = true; void Promise.allSettled([getHealth(), getReadiness()]).then(([health, ready]) => { if (active) setState(health.status === 'rejected' ? 'offline' : ready.status === 'fulfilled' ? 'ready' : 'limited') }); return () => { active = false } }, [])
  const color = state === 'ready' ? 'bg-emerald-400' : state === 'offline' ? 'bg-rose-400' : 'bg-amber-400'
  return <span className="flex shrink-0 items-center gap-2 text-xs text-slate-400" title="API and database readiness"><span className={`h-2 w-2 rounded-full ${color}`} />{state}</span>
}
