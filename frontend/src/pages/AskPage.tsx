import { SemanticSearch } from '../components/SemanticSearch'
import { useDocuments } from '../context/DocumentsContext'

export function AskPage() {
  const { documents } = useDocuments()
  return <div className="grid gap-6"><section className="rounded-2xl border border-cyan-900/60 bg-cyan-950/20 p-5"><p className="text-sm font-medium text-cyan-200">Evidence retrieval</p><p className="mt-1 max-w-3xl text-sm leading-6 text-slate-300">Search retrieves relevant source passages. It does not yet synthesize a grounded answer; that arrives in v0.2.2.</p></section><SemanticSearch documents={documents} /></div>
}
