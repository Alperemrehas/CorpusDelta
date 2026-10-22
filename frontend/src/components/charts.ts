/** Shared helpers for the inline SVG charts. Colours are workbench tokens; semantic colour is never used for direction. */
export const chartColors = {
  ink: '#161a20',
  ink2: '#5b6573',
  rule: '#e2e6eb',
  ruleStrong: '#c8cfd8',
  paper: '#ffffff',
  accent: '#1b6f8e',
  accentSoft: '#9ec9d8',
}

/** Evenly spaced round-number ticks that always include zero when the domain spans it. */
export function niceTicks(min: number, max: number, target = 5): number[] {
  const span = max - min || 1
  const rough = span / Math.max(1, target - 1)
  const magnitude = 10 ** Math.floor(Math.log10(rough))
  const normalized = rough / magnitude
  const step = (normalized >= 5 ? 10 : normalized >= 2 ? 5 : normalized >= 1 ? 2 : 1) * magnitude
  const first = Math.ceil(min / step) * step
  const ticks: number[] = []
  for (let value = first; value <= max + step / 2; value += step) ticks.push(Number(value.toFixed(10)))
  return ticks
}

export function formatTick(value: number): string {
  const absolute = Math.abs(value)
  if (absolute >= 1_000_000) return `${(value / 1_000_000).toFixed(absolute % 1_000_000 === 0 ? 0 : 1)}M`
  if (absolute >= 10_000) return `${(value / 1_000).toFixed(absolute % 1_000 === 0 ? 0 : 1)}k`
  return Number.isInteger(value) ? String(value) : value.toFixed(2).replace(/\.?0+$/, '')
}

export function truncateLabel(label: string, maxCharacters: number): string {
  return label.length > maxCharacters ? `${label.slice(0, Math.max(1, maxCharacters - 1))}…` : label
}
