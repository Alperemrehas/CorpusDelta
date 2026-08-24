import { useEffect, useMemo, useState } from 'react'
import { semanticSearch, type SearchResult } from '../api/embeddings'
import type { DocumentSummary } from '../api/documents'

export function SemanticSearch({ documents }: { documents: DocumentSummary[] }) {
  const [query, setQuery] = useState('')
  const [documentId, setDocumentId] = useState('')
  const families = useMemo(() => Array.from(new Set(documents.filter((document) => document.status === 'READY').map((document) => document.family_key))).sort(), [documents])
  const [family, setFamily] = useState('')
  const [results, setResults] = useState<SearchResult[]>([])
  const [error, setError] = useState<string | null>(null)
  const [searching, setSearching] = useState(false)

  useEffect(() => { if (!family && families.length) setFamily(families.includes('cwix_recommendations') ? 'cwix_recommendations' : families[0]) }, [families, family])

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setSearching(true)
    setError(null)
    try {
      const response = await semanticSearch({
        query,
        top_k: 10,
        ...(documentId ? { document_ids: [documentId] } : {}),
        ...(!documentId && family ? { family_key: family } : {}),
      })
      setResults(response.results)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Search failed')
    } finally {
      setSearching(false)
    }
  }

  return (
    <section className="rounded-2xl border border-slate-700 bg-slate-900/70 p-6 lg:col-span-2">
      <h2 className="text-xl font-semibold text-white">Semantic evidence search</h2>
      <p className="mt-2 text-sm text-slate-400">Results are supporting source evidence, not a synthesized answer.</p>
      <form className="mt-4 grid gap-3 lg:grid-cols-[1fr_14rem_16rem_auto]" onSubmit={(event) => void submit(event)}>
        <input className="field" required value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search report evidence…" />
        <select className="field" value={family} onChange={(event) => { setFamily(event.target.value); setDocumentId('') }}>
          <option value="">All families</option>{families.map((value) => <option value={value} key={value}>{value}</option>)}
        </select>
        <select className="field" value={documentId} onChange={(event) => setDocumentId(event.target.value)}>
          <option value="">All documents in scope</option>
          {documents.map((document) => <option key={document.id} value={document.id}>{document.title}</option>)}
        </select>
        <button className="rounded-lg bg-cyan-300 px-5 py-2 font-medium text-slate-950" disabled={searching}>{searching ? 'Searching…' : 'Search'}</button>
      </form>
      {error && <p className="mt-3 text-sm text-rose-200">{error}</p>}
      <div className="mt-5 grid gap-3">
        {results.map((result) => (
          <article className="rounded-xl border border-slate-700 bg-slate-950/50 p-4" key={result.chunk_id}>
            <div className="flex justify-between gap-4 text-sm">
              <span className="font-medium text-white">#{result.rank} {result.document_title} ({result.year})</span>
              <span className="font-mono text-cyan-300">{result.similarity.toFixed(4)}</span>
            </div>
            <p className="mt-1 text-xs text-slate-400">{result.section_title ?? 'Document root'} · pages {result.page_numbers.join(', ') || '—'}</p>
            <p className="mt-3 line-clamp-4 text-sm leading-6 text-slate-300">{result.raw_text}</p>
          </article>
        ))}
      </div>
    </section>
  )
}
