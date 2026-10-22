/** Loading, empty, and error text share one voice: say what is happening and what to do next. */
export function StateMessage({ kind, children, className = '' }: { kind: 'loading' | 'empty' | 'error'; children: React.ReactNode; className?: string }) {
  if (kind === 'error') {
    return (
      <p className={`rounded-control border border-removed/30 bg-removed-tint px-3 py-2 text-sm text-removed ${className}`} role="alert">
        {children}
      </p>
    )
  }
  return (
    <p aria-live={kind === 'loading' ? 'polite' : undefined} className={`text-sm text-muted ${className}`} role={kind === 'loading' ? 'status' : undefined}>
      {children}
    </p>
  )
}
