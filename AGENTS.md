# CorpusDelta Agent Instructions

CorpusDelta is a local-first document intelligence project for comparing
editions of recurring PDF reports.

## Source of truth

Read and follow `docs/ARCHITECTURE.md` before making architectural or
implementation decisions. `docs/POC_SPEC.md` records the historical POC scope
and acceptance results.

## Development rules

- Work incrementally.
- Do not implement features outside the current milestone.
- Explain any changes to the architecture documented in
  `docs/ARCHITECTURE.md`.
- Prefer deterministic processing over LLM calls whenever possible.
- Core backend services must remain independent of frontend and
  agent/orchestration frameworks.
- Use type hints and tests for backend logic.
- Keep configuration in environment variables.
- Never hard-code Ollama URLs, model names, thresholds, or paths.
- Run relevant tests after implementation.
- Report any unresolved failures.
- Do not silently substitute technologies from the specification.

## Current branch strategy

Development work occurs on feature branches.
Do not merge into `main`.

## Project priorities

Correctness and evidence traceability are more important than UI polish.
