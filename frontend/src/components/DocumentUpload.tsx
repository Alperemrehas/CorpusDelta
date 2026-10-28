import { type FormEvent, useState } from 'react'
import { uploadDocument } from '../api/documents'
import { Button } from './ui/Button'
import { Dialog } from './ui/Dialog'
import { StateMessage } from './ui/StateMessage'

/** The add-documents workflow: one focused dialog over the existing upload endpoint and fields. */
export function DocumentUploadDialog({ open, onClose, onUploaded }: { open: boolean; onClose: () => void; onUploaded: (title: string) => void }) {
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const file = form.get('file')
    if (!(file instanceof File) || !file.name.toLowerCase().endsWith('.pdf')) {
      setError('Choose a PDF file.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const created = await uploadDocument(form)
      formElement.reset()
      onUploaded(created.title)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Upload failed.')
    } finally {
      setSubmitting(false)
    }
  }

  function close() {
    if (submitting) return
    setError(null)
    onClose()
  }

  return (
    <Dialog description="Each upload is one edition of a recurring report. Processing starts automatically after upload." labelledBy="upload-dialog-title" onClose={close} open={open} title="Add a document">
      <form className="grid gap-4" onSubmit={(event) => void submit(event)}>
        <label className="grid gap-1 text-xs font-medium text-muted">
          PDF file
          <input accept="application/pdf,.pdf" className="field font-normal file:mr-3 file:rounded-[4px] file:border-0 file:bg-surface-3 file:px-2 file:py-0.5 file:text-xs file:font-medium file:text-graphite" name="file" required type="file" />
        </label>
        <label className="grid gap-1 text-xs font-medium text-muted">
          Title
          <input className="field font-normal" maxLength={500} name="title" placeholder="As it should appear in the corpus" required />
        </label>
        <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_9rem]">
          <label className="grid gap-1 text-xs font-medium text-muted">
            Family key
            <input className="field font-mono font-normal" name="family_key" pattern="[a-z0-9]+(?:_[a-z0-9]+)*" placeholder="lowercase_words" required title="Lowercase letters, digits, and single underscores" />
            <span className="font-normal">The recurring report series this edition belongs to. Reuse the same key for every edition of the same report.</span>
          </label>
          <label className="grid gap-1 text-xs font-medium text-muted">
            Edition year
            <input className="field font-mono font-normal" max="9999" min="1000" name="year" placeholder="YYYY" required type="number" />
            <span className="font-normal">The year this edition represents.</span>
          </label>
        </div>
        {error && <StateMessage kind="error">{error}</StateMessage>}
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-4">
          <Button disabled={submitting} onClick={close}>
            Cancel
          </Button>
          <Button disabled={submitting} type="submit" variant="primary">
            {submitting ? 'Uploading…' : 'Upload and process'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
