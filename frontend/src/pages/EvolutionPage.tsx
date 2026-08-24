import { useCallback } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { FamilyEvolution } from '../components/FamilyEvolution'
import { useDocuments } from '../context/DocumentsContext'

export function EvolutionPage() {
  const { familyKey } = useParams(); const navigate = useNavigate(); const { documents } = useDocuments()
  const selectFamily = useCallback((family: string) => { void navigate(`/evolution/${encodeURIComponent(family)}`, { replace: Boolean(familyKey) }) }, [familyKey, navigate])
  return <FamilyEvolution documents={documents} initialFamily={familyKey ? decodeURIComponent(familyKey) : undefined} onFamilyChange={selectFamily} />
}
