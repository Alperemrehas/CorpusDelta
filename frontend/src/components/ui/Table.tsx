import { Button } from './Button'

/**
 * Scroll container plus table. Inside a flush Section the table runs edge to edge; standalone it gets
 * its own surface border. `maxHeight` turns on vertical scrolling with a sticky header.
 */
export function TableFrame({
  caption,
  description,
  captionHidden = false,
  children,
  className = '',
  standalone = false,
  maxHeight,
}: {
  caption?: React.ReactNode
  description?: React.ReactNode
  captionHidden?: boolean
  children: React.ReactNode
  className?: string
  standalone?: boolean
  maxHeight?: string
}) {
  return (
    <div
      className={`min-w-0 max-w-full ${maxHeight ? 'overflow-auto' : 'overflow-x-auto'} ${standalone ? 'rounded-surface border border-border bg-surface shadow-surface' : ''} ${className}`}
      style={maxHeight ? { maxHeight } : undefined}
    >
      <table className="w-full border-collapse text-sm [&_thead_th]:sticky [&_thead_th]:top-0 [&_thead_th]:z-10">
        {caption && (
          <caption className={captionHidden ? 'sr-only' : 'px-4 pb-2 pt-3 text-left text-sm font-medium text-graphite'}>
            {caption}
            {description && <span className="mt-0.5 block text-xs font-normal text-muted">{description}</span>}
          </caption>
        )}
        {children}
      </table>
    </div>
  )
}

export const th = 'border-b border-border bg-surface-2 px-3 py-2 text-left align-bottom text-xs font-medium text-muted first:pl-4 last:pr-4'
export const thNum = `${th} text-right`
export const td = 'border-b border-border px-3 py-2.5 align-top text-graphite first:pl-4 last:pr-4 group-hover/row:bg-surface-2'
export const tdMuted = `${td} text-muted`
export const tdNum = `${td} whitespace-nowrap text-right font-mono tabular-nums`
export const tdMono = `${td} font-mono text-xs`
/** Put this on each body row so cells pick up the hover tint. */
export const tr = 'group/row'

export function Pagination({
  page,
  pageCount,
  onPage,
  label = 'Table pages',
  className = '',
}: {
  page: number
  pageCount: number
  onPage: (page: number) => void
  label?: string
  className?: string
}) {
  if (pageCount <= 1) return null
  return (
    <nav aria-label={label} className={`flex items-center justify-end gap-3 ${className}`}>
      <Button disabled={page === 0} onClick={() => onPage(page - 1)} size="sm">
        Previous
      </Button>
      <span className="font-mono text-xs tabular-nums text-muted">
        Page {page + 1} of {pageCount}
      </span>
      <Button disabled={page + 1 >= pageCount} onClick={() => onPage(page + 1)} size="sm">
        Next
      </Button>
    </nav>
  )
}
