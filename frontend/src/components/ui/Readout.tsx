/** A row of readings that share one surface and rule. Never a row of floating cards. */
export function Readout({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <dl className={`grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-3 lg:grid-cols-5 ${className}`}>{children}</dl>
}

export function Reading({ label, value, note }: { label: string; value: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="min-w-0 lg:border-l lg:border-border lg:pl-4 lg:first:border-l-0 lg:first:pl-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 font-mono text-xl leading-7 tabular-nums text-graphite">{value}</dd>
      {note && <dd className="text-xs text-muted">{note}</dd>}
    </div>
  )
}
