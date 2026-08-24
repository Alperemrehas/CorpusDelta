import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { listDocuments, type DocumentSummary } from '../api/documents'

interface DocumentContextValue { documents: DocumentSummary[]; loading: boolean; error: string | null; refresh: () => Promise<void> }
const DocumentsContext = createContext<DocumentContextValue | null>(null)

export function DocumentProvider({ children }: { children: React.ReactNode }) {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const refresh = useCallback(async () => { try { const result = await listDocuments(); setDocuments(result.items); setError(null) } catch (reason) { setError(reason instanceof Error ? reason.message : 'Documents are unavailable') } finally { setLoading(false) } }, [])
  useEffect(() => { void refresh() }, [refresh])
  useEffect(() => { if (!documents.some((document) => ['UPLOADED', 'PROCESSING'].includes(document.status))) return; const timer = window.setInterval(() => void refresh(), 3000); return () => window.clearInterval(timer) }, [documents, refresh])
  const value = useMemo(() => ({ documents, loading, error, refresh }), [documents, loading, error, refresh])
  return <DocumentsContext.Provider value={value}>{children}</DocumentsContext.Provider>
}

// The provider and its colocated hook form one small application-data boundary.
// eslint-disable-next-line react-refresh/only-export-components
export function useDocuments() { const context = useContext(DocumentsContext); if (!context) throw new Error('useDocuments must be used inside DocumentProvider'); return context }
