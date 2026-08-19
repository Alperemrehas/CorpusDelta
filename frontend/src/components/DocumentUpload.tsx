import { type FormEvent, useState } from 'react'
import { uploadDocument } from '../api/documents'

export function DocumentUpload({ onUploaded }: { onUploaded: () => void }) {
  const [submitting, setSubmitting] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const file = form.get('file')
    if (!(file instanceof File) || !file.name.toLowerCase().endsWith('.pdf')) {
      setMessage('Choose a PDF file.')
      return
    }
    setSubmitting(true)
    setMessage(null)
    try {
      await uploadDocument(form)
      formElement.reset()
      setMessage('Upload accepted for processing.')
      onUploaded()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Upload failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section className="rounded-2xl border border-slate-700 bg-slate-900/70 p-6">
      <h2 className="text-xl font-semibold text-white">Upload a report</h2>
      <form className="mt-5 grid gap-4 sm:grid-cols-2" onSubmit={submit}>
        <label className="grid gap-2 text-sm text-slate-300 sm:col-span-2">
          PDF file
          <input className="field" name="file" type="file" accept="application/pdf,.pdf" required />
        </label>
        <label className="grid gap-2 text-sm text-slate-300">
          Title
          <input className="field" name="title" maxLength={500} required />
        </label>
        <label className="grid gap-2 text-sm text-slate-300">
          Family key
          <input className="field" name="family_key" pattern="[a-z0-9]+(?:_[a-z0-9]+)*" required />
        </label>
        <label className="grid gap-2 text-sm text-slate-300">
          Year
          <input className="field" name="year" type="number" min="1000" max="9999" required />
        </label>
        <div className="flex items-end">
          <button
            className="w-full rounded-lg bg-cyan-300 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
            disabled={submitting}
          >
            {submitting ? 'Uploading…' : 'Upload PDF'}
          </button>
        </div>
      </form>
      {message && <p className="mt-4 text-sm text-slate-300">{message}</p>}
    </section>
  )
}
