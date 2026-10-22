import { useEffect, useState } from 'react'
import { getFamilyTemporalAnalysis, type FamilyTemporalAnalysis } from '../api/temporal'

export type FamilyAnalysisState = 'idle' | 'loading' | 'ready' | 'unavailable'

/** Loads the existing family temporal analysis (timeline pairs and lineage) for context panels. */
export function useFamilyAnalysis(family: string): { analysis: FamilyTemporalAnalysis | null; state: FamilyAnalysisState } {
  const [analysis, setAnalysis] = useState<FamilyTemporalAnalysis | null>(null)
  const [state, setState] = useState<FamilyAnalysisState>('idle')
  useEffect(() => {
    if (!family) {
      setAnalysis(null)
      setState('idle')
      return
    }
    let active = true
    setState('loading')
    getFamilyTemporalAnalysis(family)
      .then((next) => {
        if (!active) return
        setAnalysis(next)
        setState('ready')
      })
      .catch(() => {
        if (!active) return
        setAnalysis(null)
        setState('unavailable')
      })
    return () => {
      active = false
    }
  }, [family])
  return { analysis, state }
}
