# Contributing to CorpusDelta

CorpusDelta is preparing v0.4.0-alpha.1. Small, focused contributions are welcome;
discuss substantial scope changes in an issue before implementation. Acceptance
depends on correctness, project scope, review capacity, and maintainability.

## Principles

1. Deterministic evidence first: preserve exact document, page, table, item, and
   numeric provenance. Missing values never become zero.
2. Temporal intelligence second: preserve exact identities and continuity
   boundaries; do not bridge gaps or invent lineage.
3. AI interpretation last: models explain supplied authority and remain subject
   to validation. Model failure must leave deterministic results usable.

The comparison engine owns pairwise findings. The temporal engine derives
lineage and numeric series from those findings. Ask uses their evidence. Keep
backend services independent of frontend and orchestration frameworks. See the
[architecture guide](docs/ARCHITECTURE.md).

## Workflow

- Follow the [Quick Start](README.md#quick-start) for setup and the
  [development guide](docs/DEVELOPMENT.md) for local checks. Keep configuration
  in environment variables; do not commit your local `.env`.
- Work on a feature branch and open a focused pull request. Target the integration
  branch designated by the maintainer; do not push directly to `main` or `develop`.
- Explain the problem, resulting behavior, relevant tests, and limitations.
  Keep unrelated formatting, dependency upgrades, and refactoring separate.
- Add meaningful regression tests for behavioral changes. Backend changes should
  retain type hints and pass relevant pytest tests, Ruff, and strict mypy checks.
  Frontend changes should pass `npm run lint`, `npm run typecheck`, and
  `npm run build`. Run `git diff --check` before submitting.
- Mock models in ordinary automated tests. Run integration/runtime checks when
  relevant; do not require contributors to have private reports or particular
  personal workflow tools. Report tests that could not be run.
- Public-alpha UI is frozen. Limit UI changes to release blockers, material
  accessibility failures, or concrete usability defects exposed by public demos
  or documentation until that freeze is lifted.

## Public repository hygiene

Use generic synthetic fixtures such as Annual Report 2024, Entity A, and Metric A.
Never submit private report text, deployment names, identifiers, real runtime
questions/results, secrets, screenshots, or logs. Reproduce issues with synthetic
data. Do not commit generated builds, caches, or unrelated historical artifacts.

Do not add AI attribution or automated co-author trailers to commits. Contributors
remain responsible for reviewing submitted work, its provenance, and its license.
Preserve required third-party copyright and license notices.

By intentionally submitting a contribution for inclusion, you agree it is
provided under the project's [Apache-2.0 license](LICENSE), consistent with its
contribution terms. Submit only work you have the right to contribute, and identify
any third-party material and its separate terms. This does not relicense fonts,
models, or other third-party assets.

For bugs, provide reproducible steps, expected/actual behavior, and relevant
version information using sanitized synthetic data. For features, explain the
user need and fit with existing evidence authority. Security reports follow
[SECURITY.md](SECURITY.md), not public bug templates. Participation follows the
[Code of Conduct](CODE_OF_CONDUCT.md).
