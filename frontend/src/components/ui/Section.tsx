/** The one functional surface: white, 1px border, 10px radius, restrained elevation. */
export function Surface({
  children,
  tone = 'default',
  className = '',
  padded = true,
}: {
  children: React.ReactNode
  tone?: 'default' | 'secondary'
  className?: string
  padded?: boolean
}) {
  return (
    <div className={`min-w-0 rounded-surface border border-border ${tone === 'secondary' ? 'bg-surface-2' : 'bg-surface shadow-surface'} ${padded ? 'p-5' : ''} ${className}`}>
      {children}
    </div>
  )
}

/**
 * A functional zone with a heading, optional description and actions, rendered as one surface.
 * Hierarchy within the zone comes from typography and rules, never from another surface.
 */
export function Section({
  title,
  description,
  aside,
  children,
  as: Heading = 'h2',
  id,
  className = '',
  tone = 'default',
  flush = false,
}: {
  title: React.ReactNode
  description?: React.ReactNode
  aside?: React.ReactNode
  children: React.ReactNode
  as?: 'h2' | 'h3'
  id?: string
  className?: string
  tone?: 'default' | 'secondary'
  /** Let a table or list run edge to edge inside the surface. */
  flush?: boolean
}) {
  return (
    <section
      aria-labelledby={id}
      className={`min-w-0 overflow-hidden rounded-surface border border-border ${tone === 'secondary' ? 'bg-surface-2' : 'bg-surface shadow-surface'} ${className}`}
    >
      <div className={`flex flex-wrap items-start justify-between gap-x-6 gap-y-2 px-5 pt-4 ${flush ? 'pb-3' : 'pb-0'}`}>
        <div className="min-w-0">
          <Heading className={Heading === 'h2' ? 'text-lg font-semibold tracking-tight' : 'text-base font-semibold'} id={id}>
            {title}
          </Heading>
          {description && <p className="measure mt-0.5 text-sm text-muted">{description}</p>}
        </div>
        {aside && <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">{aside}</div>}
      </div>
      <div className={flush ? 'border-t border-border' : 'px-5 pb-5 pt-4'}>{children}</div>
    </section>
  )
}
