You are implementing CorpusDelta POC v0.1.

PURPOSE

Build a local-first web application for comparing very large PDF reports.

Reports belong to document families and years.

Documents from the same family are expected to retain a largely stable
structure across years. Comparisons between the same family across years
must therefore be structure-aware and deterministic wherever possible.

Documents from different families can have entirely different structures.
Comparisons between different families must therefore use semantic
alignment, retrieval, and evidence-grounded LLM analysis.

CORE PRINCIPLE

Do not treat the LLM as the database, parser, calculator, or comparison
orchestrator.

Use deterministic code for:
- parsing
- structure extraction
- table extraction
- numerical calculations
- matching known structures
- persistence
- retrieval

Use the LLM for:
- semantic relationship validation
- qualitative comparison
- interpretation
- contradiction detection
- synthesis

Every analytical claim must be traceable to source evidence including
document, section, and page number.

TECHNOLOGY

Frontend:
React + TypeScript + Vite + Tailwind

Backend:
Python 3.12
FastAPI
SQLAlchemy
Alembic

Processing:
Docling
Docling HybridChunker

Persistence:
PostgreSQL
pgvector

Background jobs:
Celery
Redis

Local AI:
Ollama
gpt-oss:20b for reasoning/generation
embeddinggemma for embeddings

Ollama runs outside Docker and is accessed through configurable
OLLAMA_BASE_URL.

ARCHITECTURE

The application must remain modular.

Core document processing and comparison services must have no dependency
on React, Langflow, Chainlit, or any agent framework.

Implement two comparison strategies:

1. TEMPORAL

Used when document_a.family_key == document_b.family_key.

Prefer:
exact structural matching
→ normalized heading matching
→ structural fuzzy matching
→ semantic fallback.

Perform deterministic table and numeric comparisons before invoking the LLM.

2. CROSS_REPORT

Used when document families differ.

Create section/chunk embeddings.
Retrieve semantic candidates.
Validate candidate relationships.
Retrieve supporting evidence.
Perform evidence-grounded LLM comparison.

LLM OUTPUT

Use structured JSON schemas and validate every model response with Pydantic.

Do not rely on free-form LLM output for internal processing.

INGESTION

Upload
→ store original
→ Celery ingestion job
→ Docling parse
→ save DoclingDocument
→ extract sections/tables
→ HybridChunker
→ ingestion READY.

Indexing is a separate recoverable lifecycle:

ingestion READY
→ automatic or manual Celery embedding job
→ title-aware EmbeddingGemma inputs over persisted contextualized chunks
→ pgvector
→ embedding READY.

Embedding rows retain source and embedding-configuration fingerprints plus the resolved Ollama
model digest. Changing the model, digest, dimension, or document input template requires
re-indexing. Milestone 3 uses exact cosine retrieval as its correctness baseline and does not
reparse PDFs or rechunk documents.

Do not use the generative LLM during normal document ingestion.

COMPARISON

Comparison requests must run asynchronously using the worker.

For same-family documents, canonicalize direction from the older year to the newer year and use a
snapshot-aware temporal comparison identity. Prefer deterministic section-path, normalized-heading,
table, and numeric comparison, with bounded current-vector fallback only for unresolved alignment.
Persist generic comparison items and compact immutable human-readable evidence snapshots. A parent
section is modified when an analytically relevant child table or numeric value changes. Milestone 4
does not use gpt-oss; qualitative interpretation is deferred to Milestone 4B.

Temporal processing is an independent recoverable lifecycle:

same-family READY documents
→ deterministic structural alignment
→ deterministic table/numeric comparison
→ optional constrained current-vector fallback
→ persisted evidence-backed temporal comparison.

Store intermediate comparison items, not only the final report.

Generate the final report through hierarchical synthesis rather than
sending entire documents to the LLM.

POC SCOPE

One application.
No authentication.
No workspace/project hierarchy.
PDF only.
Manual family and year metadata.
Local filesystem storage.
Local Ollama only.
Markdown and JSON export.

DO NOT IMPLEMENT

Authentication
multi-tenancy
workspaces
projects
Langflow
LangGraph
Chainlit
knowledge graph
Neo4j
Qdrant
cloud models
automatic family classification
chat
PDF/DOCX report generation
advanced chart/image interpretation.

QUALITY

Use type hints.
Keep services small and independently testable.
Use dependency injection where appropriate.
Use Alembic for database changes.
Provide unit tests for matching and comparison logic.
Mock Ollama in normal automated tests.
Handle worker failures cleanly.
Never swallow exceptions silently.
Maintain useful structured logs.
Keep configuration in environment variables.
Do not hard-code model names, URLs, thresholds, or file locations.

The primary success criterion is not UI completeness.

The POC succeeds when two real large reports can be ingested and both:
same-family temporal comparison and different-family semantic comparison
produce detailed, source-traceable analytical results.

MILESTONE ROADMAP

- M1 — Foundation: COMPLETE
- M2 — Document Ingestion: COMPLETE
- M3 — Embeddings & Retrieval: COMPLETE
- M4 — Deterministic Temporal Comparison: COMPLETE
- M4B — Evidence-Grounded AI Interpretation: COMPLETE FOR POC
- M5 — Multi-Report Temporal Analysis: COMPLETE
  - M5.1 — Family Timeline + Adjacent Comparison Plan: COMPLETE
  - M5.2 — Deterministic Temporal Lineage + Evolution Findings: COMPLETE
  - M5.3 — API + 3-Edition Acceptance: COMPLETE
- M6 — Cumulative Event/Corpus Evolution and Final POC UI: COMPLETE FOR POC
  - M6.1 — Deterministic Family Evolution Integration: COMPLETE
  - M6.2 — Final POC UI + Runtime Acceptance: COMPLETE
- v0.2 — Product Experience: COMPLETE
  - v0.2.1 — Application Shell + Information Architecture: COMPLETE
  - v0.2.2 — Grounded Ask CorpusDelta: COMPLETE
  - v0.2.3 — Analytical Ask + Final Integration: COMPLETE
- v0.4 — Evidence-Aware Ask & Structured Intelligence: IN PROGRESS
  - v0.4 Slice 1 — AI Interpretation Trust & Validation: COMPLETE
  - v0.4 Slice 2 — Deterministic Ask Planner + Evidence-Aware Answer Composition: IN ACCEPTANCE

V0.4 SLICE 2 DETERMINISTIC ASK PLANNER + EVIDENCE-AWARE ANSWER COMPOSITION

Ask executes one deterministic pipeline: question → intent and temporal-candidate parsing →
descriptor catalog → `AskPlanner` → `AskPlan` → exactly one deterministic authority → deterministic
`AskAnswerBrief` → optional validated model wording → UI. No model participates in planning.

The planner owns intent, temporal scope, edition resolution, authority selection, constraints, and
eligibility. Operator precedence is fixed: ranking, pattern, numeric series, multi-edition evolution,
pairwise change, structured lookup, document lookup. Temporal syntax is parsed independently of
availability (bounded year syntax, ranges, latest/previous editions, multi-edition language) and
never treats percentages, pages, section identifiers, or ordinary numbers as editions. Failure order
is contractual: intent → temporal candidates → edition resolution → intent × scope compatibility →
authority availability → constraint resolution → execution; the first failure wins and is returned
as a typed `AskPlanReason` with an actionable message. A recognised operator never redirects to a
broader authority, and no executor falls back to another authority.

Family or document selection is the hard outer scope. Explicit editions in the question take
precedence, then `scope.years`, then intent-specific defaults (latest READY pair for change
questions, all family editions for multi-edition analysis). Explicit editions outside the selected
documents fail as `EDITION_NOT_AVAILABLE` instead of disappearing during retrieval. Exact pair
execution requires an existing READY comparison; Ask never creates one. Temporal lineage is built
only for temporal or numeric intents, never for document or structured lookups.

The deterministic Answer Brief is the primary user-visible truth: a direct answer, bounded key
findings with presentation-only salience labels derived from existing authority (largest increase or
decrease, reversal, persistent direction, added, removed, notable change, evidence gap),
authority-specific detail blocks that reference existing analysis identities, evidence references,
honest coverage, and limitations. The composer never recomputes or reformats values and never
characterises significance or cause. The optional local model receives only the bounded brief plus
aliased citations, may improve wording only, and is rejected when it introduces unsupported numbers,
evidence, completeness claims, continuity across boundaries, or causal and significance language.
When the model is unavailable or rejected, the same brief is shown as `EVIDENCE_ONLY`. Clarification
and unsupported plans return `CLARIFICATION_REQUIRED` or `UNSUPPORTED_REQUEST` without retrieval,
analysis, or synthesis. The Ask page shows the direct answer, key findings, analytical detail,
evidence, and coverage first; planner enums and identifiers stay under technical details.

V0.2.3 ANALYTICAL ASK

Explicit two-edition analytical questions remain `PAIRWISE_CHANGE`. CorpusDelta projects the
complete eligible READY M4 table/numeric population before applying independent response and model
bounds. The read-only projection preserves dimension and metric identity, requested metric order,
exact M4 values and deltas, canonical numeric displays, evidence ownership, and explicit unavailable
states. Blank cells and missing M4 numeric items never become zero, unchanged claims, or newly
calculated authority.

Deterministic key changes rank existing absolute deltas only within the same metric. Evidence is
canonically deduplicated by comparison, item, and evidence identity. The Ask workspace renders the
projection as key changes, a paginated comparison table, an authority-only SVG chart, sources, and
technical details. If bounded local-model synthesis is unavailable or fails strict validation, the
same deterministic analytical result remains usable as `EVIDENCE_ONLY`. M4 remains pairwise
numeric/table authority, and M5 remains multi-edition temporal authority.

V0.2.2 GROUNDED ASK CORPUSDELTA

`POST /api/ask` provides synchronous, non-persistent grounded questions over an explicit family,
selected READY documents, or all READY documents. A conservative deterministic router selects
document evidence, an existing READY M4 pairwise comparison, M5 temporal lineage, or an exact M5
numeric series. Document questions combine bounded pgvector retrieval with existing structured
table rows; responsibility and deadline questions therefore retain their authoritative headers,
values, report identity, and pages.

The local analysis model is only a bounded explanation layer. Model-visible short citation aliases
map back to complete CorpusDelta authority, while validation enforces citation ownership, scope,
pair/lineage identity, exact numeric-series values, lineage boundaries, and semantic-role-aware
handling of section identifiers and dates. Model unavailability or invalid output returns inspectable
deterministic facts and evidence as `EVIDENCE_ONLY`; it never initiates ingestion, comparison,
interpretation, or another write. Raw semantic evidence search remains available in the Ask
workspace.

M5 DETERMINISTIC TEMPORAL LINEAGE

M5.2 consumes the M5.1 adjacent-comparison plan without executing missing comparisons. READY M4
comparisons are chained only through exact shared middle-edition section and table identifiers.
Missing, stale, unresolved, null, or conflicting authority creates an explicit lineage boundary;
later READY pairs may start independent lineage segments.

Numeric temporal series require an exact table lineage plus normalized M4 row and column identity.
Their points and movement signs come only from persisted deterministic M4 numeric findings. Missing
unchanged numeric findings are not reconstructed from source tables, and inconsistent middle values
terminate the series. All lineage points and findings reference existing M4 comparison items and
evidence IDs. The in-memory result and its versioned fingerprint exclude timestamps and retrieval
order. M5.2 deliberately excludes persistence, APIs, and three-edition acceptance.

M5.3 exposes the deterministic result through the read-only family endpoint
`GET /api/temporal/families/{family_key}`. The response contains the M5.1 timeline and M5.2
lineage result, including explicit boundaries and M4 provenance references. M5 temporal objects are
not persisted for the POC: they are inexpensive, reproducible derivations from current persisted M4
authority. The endpoint never creates or enqueues comparisons and does not invoke an LLM. A generic
three-edition integration scenario and running-application HTTP smoke test establish the POC happy
path.

M6 FINAL POC EXPERIENCE

The final browser experience consumes the M5 family endpoint directly and derives presentation-only
summary counts without creating new authority. It displays edition and comparison readiness,
structural evolution events, exact numeric temporal series, explicit lineage boundaries, and the
M4 provenance behind every selectable finding. Numeric charts never interpolate missing values.

Stored validated pairwise interpretation is optional and read-only in the family view. Missing,
failed, stale, or unavailable AI does not block deterministic analysis. Runtime acceptance exercised
the real FastAPI and Vite applications with the generic three-edition `m5_poc_demo` family,
including evidence drawer resolution and stable browser refresh behavior.

M4B POC ACCEPTANCE

Slice 10 is complete at POC acceptance level. Real-model end-to-end validation demonstrated that
the deterministic M4 comparison remains READY when an AI interpretation is rejected, and that the
last READY interpretation remains readable until a replacement reaches READY. Fresh candidates and
packet checkpoints are isolated, and the dedicated analysis queue enforces bounded concurrency.

The interpretation boundary uses bounded structured output, packet-local evidence authority, and
deterministic comparison-item and NumericFact traceability. Invalid optional uncertainty and
limitation entries may be omitted as whole entries without rewriting model meaning. Numeric
Presentation Policy v1 provides deterministic canonical relative-percentage and percentage-point
representations while preserving exact M4 values and distinct numeric semantics. Prompt contract v4
and packet format v2 are included in interpretation configuration and packet fingerprints.

The strict validator rejects unsupported or model-altered numbers instead of silently accepting
them. Fresh-candidate creation and safe replacement were exercised through the real runtime. The
fresh v4/packet-v2 candidate did not complete every packet; remaining failures are local-model
strict-contract compliance and reliability hardening concerns, not corruption of deterministic
comparison results. They are non-blocking for M5 and tracked in `docs/TODO.md`.
