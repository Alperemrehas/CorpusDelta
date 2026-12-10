# Architecture

CorpusDelta organizes recurring PDFs by family and edition. A family key groups
editions, and each uploaded document carries a title and year. Analytical
results depend on this context, the extracted structure, and the evidence
available for the requested interval.

**Deterministic evidence first. Temporal intelligence second. AI interpretation last.**

## Ingestion and indexing

FastAPI accepts PDF uploads and stores the original files on a shared document
volume. A Celery worker uses Docling to parse each PDF, retains the parsed
document, and stores queryable sections and tables in PostgreSQL. Docling's
HybridChunker produces contextualized text chunks while keeping references to
the original document structure where available.

Indexing is a separate, retryable job. Ollama embeds the persisted text chunks,
and PostgreSQL stores the vectors using pgvector. Embeddings support semantic
retrieval and limited comparison alignment fallback. The source text and its
references remain the evidence. Model or embedding configuration changes can
make an index stale and require re-indexing.

## Comparison and evolution

The comparison worker aligns sections and tables for two ready documents in the
same family, ordered from the older edition to the newer one. Matching prefers
structural identifiers and headings, with bounded vector-assisted alignment for
unresolved sections when suitable vectors are available. Comparison code
calculates differences and persists findings and evidence snapshots.

Evolution derives a family timeline from the current comparison evidence for
adjacent editions. Section and table lineage is joined through exact shared
identities in the middle edition. Numeric series require compatible table
lineage and row and column identities. Missing or conflicting evidence can break
a series. The view exposes those boundaries and traces each derived finding to
its underlying comparison items. Pattern and ranking operators use this same
temporal evidence within the question's scope.

## Ask and answer composition

Ask resolves the requested intent, edition scope, and analytical constraints
deterministically. Each executable plan chooses one authority, such as document
or table evidence, a ready pairwise comparison, or temporal lineage and series.
An unavailable plan returns a reason. Ask reads existing evidence and does not
enqueue missing comparisons.

The answer composer produces a brief with a direct answer, key findings,
analytical details, evidence references, coverage, and limitations. For eligible
answers, the local analysis model can reword a bounded brief. The application
validates the output for allowed citations and claims, including preservation of
deterministic values and coverage. When validation fails or the model is
unavailable, the brief and its evidence are still available. A dedicated worker
can also generate validated, optional interpretations for ready pairwise
comparisons.

## Services and persistence

- **Frontend** uses React, TypeScript, Vite, and Tailwind CSS. It calls FastAPI
  and renders the returned results and source references.
- **API and backend services** use Python 3.12, SQLAlchemy 2.x, and Psycopg 3.
  The backend owns persistence, routing, chronology, and readiness. Core
  analytical services are independent of the frontend and agent frameworks.
- **Storage** uses PostgreSQL 16 with pgvector for metadata, extracted
  structures, embeddings, comparisons, evidence, and stored interpretations.
  Alembic manages schema changes. The shared document volume holds original
  PDFs and parsed Docling artifacts.
- **Workers** use Celery and Redis 7.2.13. A general worker handles ingestion,
  indexing, and comparison. A dedicated analysis worker handles pairwise
  interpretations on a separate queue.
- **Model runtime** is host-native Ollama in the Compose setup. Embeddings and
  optional generative interpretation use separate configured models.

See the [Quick Start](../README.md#quick-start) and
[development guide](DEVELOPMENT.md) for setup and model configuration.
