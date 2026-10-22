import { Link } from 'react-router-dom'
import type { DocumentSummary } from '../api/documents'
import type { TemporalPair } from '../api/temporal'
import { TableFrame, td, tdMuted, tdNum, th, thNum, tr } from './ui/Table'
import { Tag } from './ui/Tag'
import { statusLabel, statusTone } from './ui/tone'

/** Readiness of the comparison between an edition and the one before it, from existing timeline pairs only. */
function comparisonCell(document: DocumentSummary, previous: DocumentSummary | undefined, pair: TemporalPair | undefined) {
  if (!previous) return <span className="text-muted">First edition</span>
  if (document.status !== 'READY' || previous.status !== 'READY') return <span className="text-muted">Waiting for ingestion</span>
  if (!pair) return <span className="text-muted">Not planned</span>
  const label = pair.comparison_state === 'READY' ? 'Ready' : pair.comparison_state === 'MISSING' ? 'Not run' : 'Stale'
  return (
    <span className="inline-flex items-center gap-2">
      <Tag tone={statusTone(pair.comparison_state)}>{label}</Tag>
      {pair.comparison_id && pair.comparison_state === 'READY' && (
        <Link className="text-xs text-accent underline-offset-2 hover:underline" to={`/compare/${pair.comparison_id}`}>
          Open
        </Link>
      )}
    </span>
  )
}

export function EditionsTable({
  editions,
  pairs,
  caption,
  captionHidden = true,
  actionsHeader,
  rowActions,
}: {
  editions: DocumentSummary[]
  pairs: TemporalPair[]
  caption: string
  captionHidden?: boolean
  actionsHeader?: string
  rowActions?: (document: DocumentSummary) => React.ReactNode
}) {
  const pairByTargetYear = new Map(pairs.map((pair) => [pair.target_year, pair]))
  return (
    <TableFrame caption={caption} captionHidden={captionHidden}>
      <thead>
        <tr>
          <th className={th} scope="col">Edition</th>
          <th className={th} scope="col">Document</th>
          <th className={th} scope="col">Ingestion</th>
          <th className={thNum} scope="col">Pages</th>
          <th className={th} scope="col">Comparison with previous</th>
          {rowActions && <th className={th} scope="col">{actionsHeader ?? 'Actions'}</th>}
        </tr>
      </thead>
      <tbody>
        {editions.map((document, index) => (
          <tr className={tr} key={document.id}>
            <th className={`${td} font-mono font-normal tabular-nums`} scope="row">
              {document.year}
            </th>
            <td className={`${td} min-w-40`}>
              <Link className="break-words text-accent underline-offset-2 hover:underline" to={`/documents/${document.id}`}>
                {document.title}
              </Link>
            </td>
            <td className={td}>
              <Tag tone={statusTone(document.status)}>{statusLabel(document.status)}</Tag>
            </td>
            <td className={tdNum}>{document.page_count ?? '—'}</td>
            <td className={`${tdMuted} whitespace-nowrap`}>{comparisonCell(document, editions[index - 1], pairByTargetYear.get(document.year))}</td>
            {rowActions && <td className={`${td} whitespace-nowrap`}>{rowActions(document)}</td>}
          </tr>
        ))}
      </tbody>
    </TableFrame>
  )
}
