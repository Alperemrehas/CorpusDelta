import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { CompactSystemStatus } from './CompactSystemStatus'

const navigation = [
  ['/', 'Overview'],
  ['/documents', 'Documents'],
  ['/compare', 'Compare'],
  ['/evolution', 'Evolution'],
  ['/ask', 'Ask'],
] as const

function pageMeta(pathname: string): { title: string; subtitle: string } {
  const [first, second] = pathname.split('/').filter(Boolean)
  switch (first) {
    case undefined:
      return { title: 'Overview', subtitle: 'What is loaded, what is ready, and where to go next.' }
    case 'documents':
      return second ? { title: 'Document', subtitle: 'Ingestion details for one edition.' } : { title: 'Documents', subtitle: 'Upload report editions and follow their ingestion.' }
    case 'compare':
      return second ? { title: 'Comparison', subtitle: 'Deterministic changes between two editions, with page evidence.' } : { title: 'Compare editions', subtitle: 'Pick a family and two of its editions to compute what changed.' }
    case 'evolution':
      return { title: 'Family evolution', subtitle: 'Structure and numeric series across every edition.' }
    case 'ask':
      return { title: 'Ask', subtitle: 'Direct answers with numbered evidence and stated coverage.' }
    default:
      return { title: 'CorpusDelta', subtitle: '' }
  }
}

function Wordmark({ compact = false }: { compact?: boolean }) {
  return (
    <NavLink aria-label="CorpusDelta overview" className="inline-flex items-center gap-2.5 text-white" to="/">
      <span aria-hidden="true" className="inline-flex h-7 w-7 items-center justify-center rounded-[7px] bg-accent">
        <svg fill="none" height="14" stroke="currentColor" strokeLinejoin="round" strokeWidth="2" viewBox="0 0 16 16" width="14">
          <path d="M8 2.5 14 13H2Z" />
        </svg>
      </span>
      <span className={`font-semibold tracking-tight ${compact ? 'text-sm' : 'text-base'}`}>CorpusDelta</span>
    </NavLink>
  )
}

function navClass(isActive: boolean, compact: boolean): string {
  const base = compact ? 'min-w-0 rounded-control px-1.5 py-1.5 text-center text-xs transition-colors duration-100 sm:px-3 sm:text-sm' : 'flex items-center gap-3 rounded-control px-3 py-2 text-sm transition-colors duration-100'
  return `${base} ${isActive ? 'bg-sidebar-2 font-medium text-white' : 'text-sidebar-text hover:bg-sidebar-2/60 hover:text-white'}`
}

export function AppShell() {
  const location = useLocation()
  const { title, subtitle } = pageMeta(location.pathname)
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_minmax(0,1fr)]">
      <aside className="hidden bg-sidebar lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="px-4 pb-4 pt-5">
          <Wordmark />
        </div>
        <nav aria-label="Primary" className="grid gap-0.5 px-3">
          {navigation.map(([to, label]) => (
            <NavLink className={({ isActive }) => navClass(isActive, false)} end={to === '/'} key={to} to={to}>
              {({ isActive }) => (
                <>
                  <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${isActive ? 'bg-accent-soft' : 'bg-transparent'}`} />
                  {label}
                </>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto border-t border-sidebar-2 px-4 py-4">
          <CompactSystemStatus dark />
          <p className="mt-1 text-xs text-sidebar-muted">Local-first document intelligence</p>
        </div>
      </aside>

      <div className="min-w-0">
        <header className="bg-sidebar lg:hidden">
          <div className="flex items-center justify-between gap-4 px-4 pt-3">
            <Wordmark compact />
            <CompactSystemStatus dark />
          </div>
          <nav aria-label="Primary" className="grid grid-cols-5 gap-1 px-3 pb-2 pt-2">
            {navigation.map(([to, label]) => (
              <NavLink className={({ isActive }) => navClass(isActive, true)} end={to === '/'} key={to} to={to}>
                {label}
              </NavLink>
            ))}
          </nav>
        </header>

        <main className="mx-auto w-full max-w-[1280px] px-4 pb-16 pt-6 sm:px-6 lg:px-8 lg:pt-8">
          <div className="mb-6">
            <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
            {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
          </div>
          <Outlet />
        </main>
      </div>
    </div>
  )
}
