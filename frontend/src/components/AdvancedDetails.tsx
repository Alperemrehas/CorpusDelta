import { Disclosure } from './ui/Disclosure'

/** Compatibility wrapper kept for surfaces not yet migrated. New code uses Disclosure directly. */
export function AdvancedDetails({ summary = 'Advanced details', children }: { summary?: string; children: React.ReactNode }) {
  return (
    <Disclosure summary={summary} technical>
      {children}
    </Disclosure>
  )
}
