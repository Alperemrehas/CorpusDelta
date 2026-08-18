# CorpusDelta Agent Instructions

CorpusDelta is a local-first document intelligence POC for comparing
very large PDF reports.

## Source of truth

Read and follow:

- `docs/POC_SPEC.md`

before making architectural or implementation decisions.

## Development rules

- Work incrementally.
- Do not implement features outside the current milestone.
- Do not change the architecture defined in `docs/POC_SPEC.md`
  without explaining why.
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

## POC priorities

Correctness and evidence traceability are more important than UI polish.