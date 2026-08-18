import { SystemStatus } from './components/SystemStatus'

export default function App() {
  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col justify-center px-6 py-16">
      <p className="mb-4 font-mono text-sm uppercase tracking-[0.25em] text-cyan-300">
        Local-first document intelligence
      </p>
      <h1 className="text-5xl font-semibold tracking-tight text-white sm:text-7xl">
        Corpus<span className="text-cyan-300">Delta</span>
      </h1>
      <p className="mt-6 max-w-2xl text-lg leading-8 text-slate-300">
        A traceable foundation for comparing large reports across editions and families.
      </p>
      <SystemStatus />
    </main>
  )
}

