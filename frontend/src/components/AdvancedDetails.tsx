export function AdvancedDetails({ summary = 'Advanced details', children }: { summary?: string; children: React.ReactNode }) {
  return <details className="rounded-xl border border-slate-800 bg-slate-950/45 p-4"><summary className="cursor-pointer text-sm font-medium text-slate-300">{summary}</summary><div className="mt-4">{children}</div></details>
}
