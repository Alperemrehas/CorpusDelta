// One semantic colour vocabulary for every status, change kind, and salience label.
// Colour carries meaning only. Direction (increase, decrease) is not evaluative and stays neutral.

export type Tone = 'neutral' | 'added' | 'removed' | 'modified' | 'uncertain' | 'accent' | 'ai'

export const toneText: Record<Tone, string> = {
  neutral: 'text-muted',
  added: 'text-added',
  removed: 'text-removed',
  modified: 'text-modified',
  uncertain: 'text-uncertain',
  accent: 'text-accent',
  ai: 'text-ai',
}

export const toneBorder: Record<Tone, string> = {
  neutral: 'border-border-strong',
  added: 'border-added',
  removed: 'border-removed',
  modified: 'border-modified',
  uncertain: 'border-uncertain',
  accent: 'border-accent',
  ai: 'border-ai',
}

export const toneFill: Record<Tone, string> = {
  neutral: 'bg-border-strong',
  added: 'bg-added',
  removed: 'bg-removed',
  modified: 'bg-modified',
  uncertain: 'bg-uncertain',
  accent: 'bg-accent',
  ai: 'bg-ai',
}

export const toneTint: Record<Tone, string> = {
  neutral: 'bg-neutral-tint text-graphite',
  added: 'bg-added-tint text-added',
  removed: 'bg-removed-tint text-removed',
  modified: 'bg-modified-tint text-modified',
  uncertain: 'bg-uncertain-tint text-uncertain',
  accent: 'bg-accent-tint text-accent',
  ai: 'bg-ai-tint text-ai',
}

export function readable(value: string): string {
  return value.toLowerCase().replaceAll('_', ' ').replace(/^./, (letter) => letter.toUpperCase())
}

/** Processing and comparison statuses: READY, FAILED, PENDING, PROCESSING, UPLOADED, MISSING, STALE_OR_INCOMPATIBLE. */
export function statusTone(status: string): Tone {
  switch (status) {
    case 'READY':
      return 'added'
    case 'FAILED':
      return 'removed'
    case 'MISSING':
    case 'STALE_OR_INCOMPATIBLE':
    case 'STALE':
      return 'modified'
    default:
      return 'neutral'
  }
}

export function statusLabel(status: string): string {
  switch (status) {
    case 'STALE_OR_INCOMPATIBLE':
      return 'Stale'
    default:
      return readable(status)
  }
}

/** Deterministic change kinds: ADDED, REMOVED, MODIFIED, UNCHANGED, UNRESOLVED, plus lineage event types. */
export function changeTone(change: string): Tone {
  switch (change) {
    case 'ADDED':
      return 'added'
    case 'REMOVED':
      return 'removed'
    case 'MODIFIED':
    case 'MODIFIED_ACROSS_EDITIONS':
      return 'modified'
    case 'UNRESOLVED':
    case 'LINEAGE_BREAK':
      return 'uncertain'
    default:
      return 'neutral'
  }
}

/** Interpretation assessments: IMPROVEMENT, REGRESSION, MIXED, NEUTRAL, UNCERTAIN. */
export function assessmentTone(assessment: string): Tone {
  switch (assessment) {
    case 'IMPROVEMENT':
      return 'added'
    case 'REGRESSION':
      return 'removed'
    case 'MIXED':
      return 'modified'
    case 'UNCERTAIN':
      return 'uncertain'
    default:
      return 'neutral'
  }
}

/** Interpretation currentness: CURRENT, STALE, UNKNOWN. */
export function currentnessTone(currentness: string): Tone {
  switch (currentness) {
    case 'CURRENT':
      return 'added'
    case 'STALE':
      return 'modified'
    default:
      return 'neutral'
  }
}
