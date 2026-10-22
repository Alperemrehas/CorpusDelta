/** A native details element with a visible chevron. Technical disclosures are quieter and hold raw data. */
export function Disclosure({
  summary,
  children,
  technical = false,
  defaultOpen = false,
  className = '',
}: {
  summary: React.ReactNode
  children: React.ReactNode
  technical?: boolean
  defaultOpen?: boolean
  className?: string
}) {
  return (
    <details className={`group ${className}`} open={defaultOpen || undefined}>
      <summary
        className={`inline-flex cursor-pointer list-none items-center gap-2 rounded-control py-1 pr-2 text-sm transition-colors duration-100 hover:text-graphite [&::-webkit-details-marker]:hidden ${technical ? 'text-muted' : 'font-medium text-graphite'}`}
      >
        <svg aria-hidden="true" className="h-3.5 w-3.5 shrink-0 text-muted transition-transform duration-100 group-open:rotate-90" fill="none" stroke="currentColor" strokeWidth="1.8" viewBox="0 0 12 12">
          <path d="M4.5 2.5l3.5 3.5-3.5 3.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span>{summary}</span>
      </summary>
      <div className="mt-2 pl-5">{children}</div>
    </details>
  )
}

/** Raw JSON or log text. */
export function CodeBlock({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return (
    <pre className={`overflow-x-auto rounded-control border border-border bg-surface-2 p-3 font-mono text-xs leading-5 text-muted ${className}`}>
      {children}
    </pre>
  )
}
