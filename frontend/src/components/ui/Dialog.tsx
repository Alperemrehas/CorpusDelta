import { useEffect, useId, useRef } from 'react'
import { Button } from './Button'

/**
 * A native <dialog> opened with showModal(), which gives focus containment, Escape handling,
 * and focus return to the opener for free. `side` renders it as a right-hand panel.
 */
export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  side = false,
  labelledBy,
}: {
  open: boolean
  onClose: () => void
  title: React.ReactNode
  description?: React.ReactNode
  children: React.ReactNode
  side?: boolean
  labelledBy?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const generatedId = useId()
  const titleId = labelledBy ?? `${generatedId}-title`
  const descriptionId = description ? `${generatedId}-description` : undefined
  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])
  return (
    <dialog
      aria-describedby={descriptionId}
      aria-labelledby={titleId}
      className={`m-0 max-h-none max-w-none border-0 bg-transparent p-0 text-graphite backdrop:bg-graphite/40 [&:not([open])]:hidden ${
        side ? 'ml-auto h-full w-full sm:w-[min(100%,40rem)]' : 'fixed inset-0 h-full w-full sm:grid sm:place-items-center sm:p-6'
      }`}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onClick={(event) => {
        if (event.target === ref.current) onClose()
      }}
      ref={ref}
    >
      <div
        className={`flex min-w-0 flex-col bg-surface shadow-raised ${
          side ? 'h-full w-full border-l border-border' : 'h-full w-full border-border sm:h-auto sm:max-h-[calc(100vh-3rem)] sm:w-[min(100%,36rem)] sm:rounded-surface sm:border'
        }`}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold tracking-tight" id={titleId}>
              {title}
            </h2>
            {description && <p className="measure mt-0.5 text-sm text-muted" id={descriptionId}>{description}</p>}
          </div>
          <Button aria-label="Close" onClick={onClose} size="sm">
            Close
          </Button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
      </div>
    </dialog>
  )
}
