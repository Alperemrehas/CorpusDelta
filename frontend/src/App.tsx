import { useCallback, useEffect, useState } from 'react'
import { getDocument, listDocuments, retryDocument, type DocumentDetail, type DocumentSummary } from './api/documents'
import { generateEmbeddings, getEmbeddingStatus, type EmbeddingStatusResponse } from './api/embeddings'
import { DocumentDetails } from './components/DocumentDetails'
import { DocumentList } from './components/DocumentList'
import { DocumentUpload } from './components/DocumentUpload'
import { SystemStatus } from './components/SystemStatus'
import { SemanticSearch } from './components/SemanticSearch'
import { TemporalComparison } from './components/TemporalComparison'
import { FamilyEvolution } from './components/FamilyEvolution'

export default function App() {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<DocumentDetail | null>(null)
  const [retrying, setRetrying] = useState(false)
  const [embeddingStatus, setEmbeddingStatus] = useState<EmbeddingStatusResponse | null>(null)
  const [indexing, setIndexing] = useState(false)

  const refresh = useCallback(async () => {
    const result = await listDocuments()
    setDocuments(result.items)
    if (selectedId) {
      const selected = await getDocument(selectedId)
      setDetail(selected)
      if (selected.status === 'READY') {
        setEmbeddingStatus(await getEmbeddingStatus(selectedId))
      }
    }
  }, [selectedId])

  useEffect(() => {
    void refresh().catch(() => undefined)
  }, [refresh])

  useEffect(() => {
    if (!documents.some((document) => ['UPLOADED', 'PROCESSING'].includes(document.status))) return
    const timer = window.setInterval(() => void refresh().catch(() => undefined), 3000)
    return () => window.clearInterval(timer)
  }, [documents, refresh])

  useEffect(() => {
    if (embeddingStatus?.status !== 'PROCESSING') return
    const timer = window.setInterval(() => void refresh().catch(() => undefined), 3000)
    return () => window.clearInterval(timer)
  }, [embeddingStatus, refresh])

  async function selectDocument(id: string) {
    setSelectedId(id)
    const selected = await getDocument(id)
    setDetail(selected)
    setEmbeddingStatus(selected.status === 'READY' ? await getEmbeddingStatus(id) : null)
  }

  async function indexDocument() {
    if (!selectedId) return
    setIndexing(true)
    try {
      setEmbeddingStatus(await generateEmbeddings(selectedId))
      await refresh()
    } finally {
      setIndexing(false)
    }
  }

  async function retry() {
    if (!selectedId) return
    setRetrying(true)
    try {
      await retryDocument(selectedId)
      await refresh()
    } finally {
      setRetrying(false)
    }
  }

  return (
    <main className="mx-auto min-h-screen max-w-6xl px-6 py-16">
      <p className="mb-4 font-mono text-sm uppercase tracking-[0.25em] text-cyan-300">
        Local-first document intelligence
      </p>
      <h1 className="text-5xl font-semibold tracking-tight text-white sm:text-7xl">
        Corpus<span className="text-cyan-300">Delta</span>
      </h1>
      <p className="mt-6 max-w-2xl text-lg leading-8 text-slate-300">
        A traceable foundation for comparing large reports across editions and families.
      </p>
      <FamilyEvolution documents={documents} />
      <div className="mt-12 grid gap-6 lg:grid-cols-2">
        <DocumentUpload onUploaded={() => void refresh()} />
        <SystemStatus />
        <DocumentList documents={documents} selectedId={selectedId} onSelect={(id) => void selectDocument(id)} />
        <DocumentDetails document={detail} retrying={retrying} onRetry={() => void retry()} embeddingStatus={embeddingStatus} indexing={indexing} onIndex={() => void indexDocument()} />
        <SemanticSearch documents={documents} />
        <TemporalComparison documents={documents} />
      </div>
    </main>
  )
}
