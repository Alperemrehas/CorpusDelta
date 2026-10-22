import { type Tone, toneFill, toneTint } from './tone'

/** A compact tinted label. Tone carries meaning; neutral tags stay quiet. */
export function Tag({ tone = 'neutral', children, className = '' }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-tag px-2 py-0.5 text-xs font-medium leading-4 ${toneTint[tone]} ${className}`}>
      {children}
    </span>
  )
}

/** An 8px status dot for inline use next to a word. */
export function Mark({ tone, className = '' }: { tone: Tone; className?: string }) {
  return <span aria-hidden="true" className={`inline-block h-2 w-2 shrink-0 rounded-full ${toneFill[tone]} ${className}`} />
}
