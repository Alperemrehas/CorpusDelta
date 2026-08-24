import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { CompactSystemStatus } from './CompactSystemStatus'

const navigation = [['/', 'Overview'], ['/documents', 'Documents'], ['/compare', 'Compare'], ['/evolution', 'Evolution'], ['/ask', 'Ask']] as const
const titles: Record<string, string> = { '/': 'Overview', '/documents': 'Documents', '/compare': 'Compare editions', '/evolution': 'Family evolution', '/ask': 'Ask CorpusDelta' }

export function AppShell() {
  const location = useLocation(); const base = `/${location.pathname.split('/').filter(Boolean)[0] ?? ''}`; const title = titles[location.pathname] ?? titles[base] ?? 'CorpusDelta'
  return <div className="min-h-screen"><header className="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur"><div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 gap-y-3 px-5 py-4 lg:px-8"><NavLink className="mr-auto text-xl font-semibold text-white" to="/">Corpus<span className="text-cyan-300">Delta</span></NavLink><nav className="order-3 flex w-full gap-1 overflow-x-auto sm:order-none sm:w-auto" aria-label="Primary navigation">{navigation.map(([to, label]) => <NavLink className={({ isActive }) => `rounded-lg px-3 py-2 text-sm font-medium transition ${isActive ? 'bg-cyan-300 text-slate-950' : 'text-slate-300 hover:bg-slate-800 hover:text-white'}`} end={to === '/'} key={to} to={to}>{label}</NavLink>)}</nav><CompactSystemStatus /></div></header><main className="mx-auto max-w-7xl px-5 py-8 lg:px-8 lg:py-12"><div className="mb-8"><p className="text-xs font-semibold uppercase tracking-[0.2em] text-cyan-300">Local-first document intelligence</p><h1 className="mt-2 text-3xl font-semibold tracking-tight text-white sm:text-4xl">{title}</h1></div><Outlet /></main></div>
}
