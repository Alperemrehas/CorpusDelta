# CorpusDelta

CorpusDelta tracks how recurring documents change over time and turns those changes into evidence-backed analytical answers.

## Why CorpusDelta

Recurring reports evolve across editions. A section moves, a table changes, or a
metric reverses direction. CorpusDelta’s temporal evidence layer connects
editions within a document family. It records deterministic changes, tracks
sections and tables across editions, and traces numeric trends back to the
source evidence for each period.

## What it does

- Organize recurring PDF reports into families and editions, and extract their
  sections, tables, and searchable text.
- Compare two editions of the same family for structural, content, table, and
  numeric changes.
- Explore how sections and tables evolve across editions, follow numeric series,
  and find recurring patterns or rank changes where the evidence supports them.
- Ask questions over a selected document scope and get a brief with findings,
  evidence references, and coverage. A local language model can optionally
  provide validated wording.

## How it works

**Deterministic evidence first. Temporal intelligence second. AI interpretation last.**

PDFs → extraction → families and editions → comparison and evolution evidence →
Ask planning → evidence-backed answer → optional validated interpretation.

Application code manages extraction, structure, matching, calculations, evidence,
persistence, chronology, coverage, routing, job orchestration, and lineage.
Ollama provides embeddings for semantic retrieval and bounded matching fallback.
A separate language model can explain supplied findings within the limits of
their evidence.

The CorpusDelta Workbench is the primary user interface and the reference
application for the backend API and deterministic analytical engine. The core
analysis is independent of the Workbench. The long-term direction is an
embeddable engine for temporal document intelligence that other applications and
workflows can use. See the [roadmap](ROADMAP.md#reusable-interfaces).

The Workbench uses React, TypeScript, Vite, and Tailwind CSS. The API uses Python
3.12, FastAPI, SQLAlchemy 2.x, Psycopg 3, and Alembic. PostgreSQL 16 with pgvector
stores application data and embeddings. Celery workers use Redis 7.2.13 for jobs,
Docling and HybridChunker process PDFs, and Ollama runs the local models.
See the [architecture guide](docs/ARCHITECTURE.md).

## Public alpha

The first public alpha is planned as **v0.4.0-alpha.1**. It is an early,
source-only release for local and self-hosted evaluation. APIs, the database
schema, and migrations may evolve. Authentication and role-based access control
are absent, so keep the development stack on a trusted machine or network.
The alpha excludes prebuilt container images, native binaries, and bundled
models or tokenizers.

## Quick Start

You need Git, Docker Desktop or Docker Engine with Docker Compose, and a running
host installation of Ollama. The default embedding model requires Ollama 0.11.10
or newer. Compose builds the frontend and backend from source, including Python
3.12 and Node.js 22 with npm, so neither language runtime needs a separate host
installation. Practical RAM and VRAM needs depend on the models you run.
See the [Ollama model page](https://ollama.com/library/embeddinggemma).

1. Clone the repository and use the source revision that contains this guide. If
   you are reading it on a branch or tag other than the default branch, check
   out that revision before copying the example configuration.

   ```bash
   git clone https://github.com/Alperemrehas/CorpusDelta.git
   cd CorpusDelta
   ```

   After selecting the revision, create the local configuration.

   ```bash
   test -f .env || cp .env.example .env
   ```

2. Request access to the default tokenizer on Hugging Face and set `HF_TOKEN` in
   your local `.env` for the initial download. This is separate from Ollama.
   Set `AUTO_INTERPRET_COMPARISONS=false` to skip automatic pairwise interpretation
   if you are starting with embeddings only. See the
   [tokenizer model card](https://huggingface.co/google/embeddinggemma-300m).

3. With Ollama running on the host, pull the embedding model. Pull
   `gpt-oss:20b` separately if you want local language-model interpretation.

   ```bash
   ollama pull embeddinggemma
   # Optional
   ollama pull gpt-oss:20b
   ```

4. From the repository root, build the services, wait for PostgreSQL and Redis,
   apply migrations, prepare the tokenizer cache, and start the workbench.

   ```bash
   docker compose build
   docker compose up --wait postgres redis
   docker compose run --rm backend uv run alembic upgrade head
   docker compose run --rm worker python -m corpusdelta.worker.prepare_tokenizer_cache
   docker compose up --wait
   ```

5. Open <http://localhost:5173>. Interactive FastAPI documentation is at
   <http://localhost:8000/docs>. For host-to-container connectivity, settings,
   and troubleshooting, see the [development guide](docs/DEVELOPMENT.md).

## First workflow

1. In **Documents**, upload two or more PDFs from one recurring series. For
   example, use the family key `annual_reports` with the titles **Annual Report
   2024**, **Annual Report 2025**, and **Annual Report 2026** and their respective
   edition years.
2. Wait for ingestion and semantic indexing to finish. Their statuses are
   tracked independently.
3. In **Compare**, run the 2024–2025 and 2025–2026 comparisons. With two editions,
   run the single available pair. Open a result and inspect its changes.
4. In **Evolution**, select the family and review its timeline, changes, and any
   gaps in evidence between editions.
5. In **Ask**, select the same family and try “What changed between the last two
   editions?” Open a source reference in the answer to inspect the evidence.

## Ask

Ask supports document lookup, structured table lookup where extraction permits
it, pairwise change, multi-edition evolution, numeric series, temporal patterns,
and change ranking. It uses the question and selected scope to resolve the
intent and editions, then routes an executable plan to one deterministic source
of analytical results. If the request is ambiguous, unsupported, or missing
required evidence, Ask explains the issue or requests clarification.

The evidence-backed answer brief is the primary result. Optional model wording
must pass validation against the brief and its allowed evidence. The brief
remains available when model wording is unavailable or rejected.

## Evidence and provenance

Findings carry source references as part of the answer. References identify the
document and edition year and point to pages, sections, or tables when those
locations are available. Changes and numeric series trace back to the
deterministic comparison items that produced them, so the values can be
reproduced from the same evidence. The workbench shows coverage and evidence
gaps where they affect an answer. Model interpretation is secondary to that
record.

## Current limitations

- Ingestion supports PDFs. Family keys and edition years are supplied at upload.
- Analytical quality depends on PDF extraction and the consistency of sections,
  tables, and numeric labels across editions. Some table formats yield only
  partial evidence for lookup or analysis.
- Comparisons are within one family. Ask needs a ready comparison for the exact
  edition pair, including non-adjacent editions. Evolution depends on ready
  adjacent comparisons and shows gaps where lineage cannot be established.

## Security and privacy

Uploaded documents may contain sensitive data. Deployers are responsible for
protecting their environment, storage, and network access. Keep the development
stack off untrusted public networks. See the [security policy](SECURITY.md).

## License

CorpusDelta source is licensed under Apache-2.0. The [root LICENSE](LICENSE)
contains the full license text.
Third-party dependencies, models, tokenizers, and assets retain their own terms.
Apache-2.0 grants no rights to documents or data you upload or process. You must
have the appropriate rights to process them. See
[Third-party notices](THIRD_PARTY_NOTICES.md) for the relevant upstream terms.

## Contributing and project direction

See the [contribution guide](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md),
and [governance](GOVERNANCE.md). The [roadmap](ROADMAP.md) covers planned areas
of work, and the [changelog](CHANGELOG.md) records tagged releases and unreleased
changes.
