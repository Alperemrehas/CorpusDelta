import type { DocumentSummary } from '../api/documents'

export function familyLabel(key: string): string {
  return key.replaceAll('_', ' ')
}

export function sortEditions(documents: DocumentSummary[]): DocumentSummary[] {
  return [...documents].sort((left, right) => left.year - right.year || left.title.localeCompare(right.title))
}
