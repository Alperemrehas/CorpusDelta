import { useId, useState } from 'react'
import { Button } from './Button'
import { type EvidenceMeta, referenceAnchor, referenceParts } from './evidence'

/**
 * Evidence is a primary product capability. Every reference carries a number, a scannable metadata
 * line (side, document, edition, page, section) and a bounded excerpt that can be expanded.
 */
const longExcerpt = (text: string) => text.length > 320 || text.split('\n').length > 4

function Excerpt({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false)
  const excerptId = useId()
  const long = longExcerpt(text)
  return (
    <div>
      <p className={`mt-1.5 whitespace-pre-wrap text-sm leading-6 text-graphite ${expanded || !long ? '' : 'line-clamp-4'}`} id={excerptId}>{text}</p>
      {long && (
        <Button aria-controls={excerptId} aria-expanded={expanded} className="mt-1" onClick={() => setExpanded((value) => !value)} size="sm" variant="quiet">
          {expanded ? 'Show less' : 'Show full excerpt'}
        </Button>
      )}
    </div>
  )
}

export function EvidenceReference({
  index,
  meta,
  excerpt,
  children,
  scope = 'evidence',
}: {
  index: number
  meta: EvidenceMeta
  excerpt?: string | null
  children?: React.ReactNode
  scope?: string
}) {
  const parts = referenceParts(meta)
  return (
    <article className="grid grid-cols-[2.5rem_minmax(0,1fr)] gap-x-3 border-t border-border py-3.5 first:border-t-0 first:pt-0 last:pb-0" id={referenceAnchor(scope, index)}>
      <span className="mt-0.5 inline-flex h-6 min-w-10 items-center justify-center rounded-tag border border-border bg-surface-2 px-1.5 font-mono text-xs tabular-nums text-muted">
        {index}
      </span>
      <div className="min-w-0">
        <p className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-sm">
          {parts.map((part, position) => {
            const isTitle = (position === 0 && !meta.side) || (position === 1 && Boolean(meta.side))
            const isSide = position === 0 && Boolean(meta.side)
            return (
              <span className={isSide ? 'rounded-tag bg-neutral-tint px-1.5 text-xs font-medium text-muted' : isTitle ? 'font-medium text-graphite' : 'font-mono text-xs text-muted'} key={`${part}-${position}`}>
                {part}
              </span>
            )
          })}
          {parts.length === 0 && <span className="font-medium">Evidence</span>}
        </p>
        {excerpt && <Excerpt text={excerpt} />}
        {children}
      </div>
    </article>
  )
}

export function EvidenceList({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <div className={className}>{children}</div>
}

/** Inline citation numbers that jump to their reference. Only ids with a known number are shown. */
export function RefMarks({ ids, numbers, scope = 'evidence', className = '' }: { ids: string[]; numbers: Map<string, number>; scope?: string; className?: string }) {
  const resolved = Array.from(new Set(ids.map((id) => numbers.get(id)).filter((value): value is number => value !== undefined))).sort((left, right) => left - right)
  if (!resolved.length) return null
  return (
    <span className={`inline-flex flex-wrap gap-1 align-middle ${className}`}>
      {resolved.map((number) => (
        <a
          className="inline-flex h-5 min-w-5 items-center justify-center rounded-[4px] bg-neutral-tint px-1 font-mono text-xs tabular-nums text-muted transition-colors duration-100 hover:bg-accent-tint hover:text-accent"
          href={`#${referenceAnchor(scope, number)}`}
          key={number}
          aria-label={`Evidence reference ${number}`}
        >
          {number}
        </a>
      ))}
    </span>
  )
}
