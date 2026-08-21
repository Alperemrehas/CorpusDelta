import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { DocumentProvider } from './context/DocumentsContext'
import { AskPage } from './pages/AskPage'
import { ComparePage } from './pages/ComparePage'
import { ComparisonDetailPage } from './pages/ComparisonDetailPage'
import { DocumentDetailPage } from './pages/DocumentDetailPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { EvolutionPage } from './pages/EvolutionPage'
import { OverviewPage } from './pages/OverviewPage'

export default function App() {
  return <DocumentProvider><Routes><Route element={<AppShell />}><Route index element={<OverviewPage />} /><Route path="documents" element={<DocumentsPage />} /><Route path="documents/:documentId" element={<DocumentDetailPage />} /><Route path="compare" element={<ComparePage />} /><Route path="compare/:comparisonId" element={<ComparisonDetailPage />} /><Route path="evolution" element={<EvolutionPage />} /><Route path="evolution/:familyKey" element={<EvolutionPage />} /><Route path="ask" element={<AskPage />} /><Route path="*" element={<Navigate to="/" replace />} /></Route></Routes></DocumentProvider>
}
