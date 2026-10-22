import { useEffect, useMemo, useState } from 'react'
import { semanticSearch, type SearchResult } from '../api/embeddings'
import type { DocumentSummary } from '../api/documents'
import { Button } from './ui/Button'
import { EvidenceList, EvidenceReference } from './ui/EvidenceReference'
import { StateMessage } from './ui/StateMessage'

export function SemanticSearch({ documents }: { documents: DocumentSummary[] }) {
  const [query, setQuery] = useState('')
  const [documentId, setDocumentId] = useState('')
  const families = useMemo(() => Array.from(new Set(documents.filter((document) => document.status === 'READY').map((document) => document.family_key))).sort(), [documents])
  const [family, setFamily] = useState('')
  const [results, setResults] = useState<SearchResult[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [searching, setSearching] = useState(false)

  useEffect(() => {
    if (!family && families.length) setFamily(families[0])
  }, [families, family])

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
      setError(reason instanceof Error ? reason.message : 'Search failed.')
    } finally {
      setSearching(false)
    }
  }

  return (
    <div>
      <p className="measure text-sm text-muted">Nearest-neighbour search over indexed text chunks. Results are supporting evidence, not an answer.</p>
      <form className="mt-3 grid gap-3 lg:grid-cols-[minmax(0,1fr)_12rem_14rem_auto] lg:items-end" onSubmit={(event) => void submit(event)}>
        <label className="grid gap-1 text-xs font-medium text-muted">
          Query
          <input className="field font-normal text-graphite" onChange={(event) => setQuery(event.target.value)} placeholder="Search report evidence" required value={query} />
        </label>
        <label className="grid gap-1 text-xs font-medium text-muted">
          Family
          <select
            className="field font-normal text-graphite"
            onChange={(event) => {
              setFamily(event.target.value)
              setDocumentId('')
            }}
            value={family}
          >
            <option value="">All families</option>
            {families.map((value) => (
              <option key={value} value={value}>
                {value.replaceAll('_', ' ')}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-xs font-medium text-muted">
          Document
          <select className="field font-normal text-graphite" onChange={(event) => setDocumentId(event.target.value)} value={documentId}>
            <option value="">All documents in scope</option>
            {documents.map((document) => (
              <option key={document.id} value={document.id}>
                {document.year}, {document.title}
              </option>
            ))}
          </select>
        </label>
        <Button disabled={searching} type="submit">
          {searching ? 'Searching…' : 'Search'}
        </Button>
      </form>
      {error && (
        <StateMessage className="mt-3" kind="error">
          {error}
        </StateMessage>
      )}
      {results && results.length === 0 && (
        <StateMessage className="mt-3" kind="empty">
          No indexed chunks matched this query in the selected scope.
        </StateMessage>
      )}
      {results && results.length > 0 && (
        <EvidenceList className="mt-4">
          {results.map((result) => (
            <EvidenceReference
              excerpt={result.raw_text}
              index={result.rank}
              key={result.chunk_id}
              meta={{ title: result.document_title, year: result.year, pages: result.page_numbers, section: result.section_title ?? 'Document root', extra: `similarity ${result.similarity.toFixed(4)}` }}
              scope="semantic"
            />
          ))}
        </EvidenceList>
      )}
    </div>
  )
}
