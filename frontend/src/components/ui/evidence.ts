/** Non-component helpers for evidence references, kept apart so the component file stays fast-refresh friendly. */
export interface EvidenceMeta {
  side?: string | null
  title?: string | null
  year?: number | string | null
  pages?: number[] | null
  section?: string | null
  extra?: string | null
}

const sideWords: Record<string, string> = { SOURCE: 'Source', TARGET: 'Target' }

export function referenceParts(meta: EvidenceMeta): string[] {
  const parts: string[] = []
  if (meta.side) parts.push(sideWords[meta.side] ?? meta.side)
  if (meta.title) parts.push(meta.title)
  if (meta.year !== null && meta.year !== undefined && meta.year !== '') parts.push(String(meta.year))
  if (meta.pages && meta.pages.length) parts.push(`p. ${meta.pages.join(', ')}`)
  if (meta.section) parts.push(meta.section)
  if (meta.extra) parts.push(meta.extra)
  return parts
}

export function referenceAnchor(scope: string, index: number): string {
  return `${scope}-ref-${index}`
}

/** Numbers references in display order. Citation ids map to 1-based numbers. */
export function numberReferences(items: { citation_id: string }[]): Map<string, number> {
  const numbers = new Map<string, number>()
  items.forEach((item) => {
    if (!numbers.has(item.citation_id)) numbers.set(item.citation_id, numbers.size + 1)
  })
  return numbers
}
