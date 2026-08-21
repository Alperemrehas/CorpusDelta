# CorpusDelta

CorpusDelta is a local-first proof of concept for comparing very large PDF reports with
source-traceable results. It provides deterministic pairwise comparison, multi-edition family
evolution, exact numeric trends, evidence drill-down, semantic retrieval, and optional validated
pairwise AI interpretation.

Ollama runs natively on the host and is reached through `OLLAMA_BASE_URL`.

## Prerequisites

- Docker Desktop or Docker Engine with Docker Compose
- `curl` for the optional command-line smoke checks
- Optional host tooling: Python 3.12 with `uv`, and Node.js 22 with npm
- Ollama 0.11.10 or newer with `embeddinggemma` installed

## First-time setup

Create the local environment file and review its development-only credentials and ports:

```bash
cp .env.example .env
```

Build the images, start the infrastructure, and apply database migrations explicitly:

```bash
docker compose build
docker compose up -d postgres redis
docker compose run --rm backend uv run alembic upgrade head
```

### Prepare the EmbeddingGemma tokenizer cache

Chunk boundaries use `google/embeddinggemma-300m` with a configurable 1536-token limit so they
remain valid when Milestone 3 adds embeddings. Accept any required model terms on Hugging Face,
export your token only in the current shell, and populate the persistent worker cache once:

```bash
export HF_TOKEN=<your-token>
docker compose run --rm -e HF_TOKEN worker \
  python -m corpusdelta.worker.prepare_tokenizer_cache
unset HF_TOKEN
```

The token is not accepted through `.env.example`, Docker build arguments, source files, or image
layers. Do not add `HF_TOKEN` to `.env`. Subsequent worker runs reuse the `huggingface_cache` volume
and fail clearly if the configured tokenizer is unavailable; no fallback tokenizer is used.

Start the application after cache preparation:

```bash
docker compose up -d backend worker frontend
docker compose ps
```

Open the frontend at <http://localhost:5173>. The API documentation is available at
<http://localhost:8000/docs>.

The backend intentionally depends only on PostgreSQL. The Celery worker depends on PostgreSQL
and Redis. Consequently, Redis failure does not make the HTTP API unavailable.

Prepare the host-native embedding model separately:

```bash
ollama pull embeddinggemma
curl --fail http://localhost:11434/api/tags
```

## Document ingestion

The frontend provides upload, status, document-list, detail, and failed-processing retry controls.
The equivalent API request is:

```bash
curl -F "file=@report.pdf;type=application/pdf" \
  -F "title=Report A 2026" \
  -F "family_key=report_a" \
  -F "year=2026" \
  http://localhost:8000/api/documents
```

Uploads are streamed to the `document_data` volume and processed asynchronously. Canonical files
are stored as `/data/documents/{document_uuid}/source.pdf` and `docling.json`; PostgreSQL stores
queryable metadata, sections, tables, and chunks. The four states are `UPLOADED`, `PROCESSING`,
`READY`, and `FAILED`. A transient retry remains `PROCESSING`; only final outcomes populate the
processing completion timestamp.

Useful endpoints:

- `GET /api/documents` — paginated summaries
- `GET /api/documents/{id}` — metadata and extraction counts
- `GET /api/documents/{id}/status` — lightweight polling
- `POST /api/documents/{id}/process` — retry `FAILED` or re-enqueue `UPLOADED`

If Redis is unavailable during upload, the API retains the PDF and `UPLOADED` database record,
returns its ID with HTTP 503, and permits re-enqueue after Redis recovers. Original PDFs remain
available when processing fails. Inspect worker diagnostics without exposing them through the API:

```bash
docker compose logs -f worker
docker compose exec backend find /data/documents -maxdepth 2 -type f
```

## Embedding and semantic search

When ingestion reaches `READY`, the worker attempts to enqueue a separate embedding job. Embedding
state is independent: `PENDING`, `PROCESSING`, `READY`, or `FAILED`. Failed publication or indexing
does not change ingestion readiness, and the frontend provides manual generation and retry actions.

Embedding input uses the stored document title and contextualized chunk text without changing the
canonical chunk:

```text
title: {document.title} | text: {contextualized_text}
```

Each chunk retains source and embedding-configuration fingerprints, the requested Ollama model,
the resolved local model digest, dimension, and timestamp. A changed model digest or template makes
the index stale and requires re-indexing. Requests use `truncate=false`; oversized input fails.

Useful endpoints:

- `POST /api/documents/{id}/embeddings` — generate, retry, or re-index
- `GET /api/documents/{id}/embeddings/status` — progress and current/stale state
- `POST /api/search` — ranked cosine-similarity evidence retrieval

```bash
curl --request POST http://localhost:8000/api/documents/<id>/embeddings
curl http://localhost:8000/api/documents/<id>/embeddings/status
curl --request POST http://localhost:8000/api/search \
  --header 'Content-Type: application/json' \
  --data '{"query":"interoperability findings","top_k":10}'
```

Search returns evidence chunks with document, section, page, and Docling-reference metadata. It does
not generate an answer or call a generative model.

## Temporal comparison

The temporal comparison workspace accepts two ingestion-READY reports with the same family and
different years. CorpusDelta canonicalizes the direction from older to newer, runs the work in
Celery, and persists section, table, numeric, and evidence items. Structural matching and Decimal
numeric calculations are deterministic. Current vectors are used only as a bounded fallback for
unresolved sections; no generative model is called.

```bash
curl --request POST http://localhost:8000/api/comparisons \
  --header 'Content-Type: application/json' \
  --data '{"document_a_id":"<older-id>","document_b_id":"<newer-id>"}'

curl http://localhost:8000/api/comparisons/<comparison-id>/status
curl 'http://localhost:8000/api/comparisons/<comparison-id>/items?limit=500'
```

Repeated requests reuse an identical active or READY snapshot. If document content or semantic-index
currentness changes, a new comparison identity is created. Failed comparisons can be retried with
`POST /api/comparisons/{id}/process`.

## Family evolution POC demo

Start the services and open <http://localhost:5173>. The Family evolution screen derives available
families from READY documents and selects `m5_poc_demo` first when the generic local POC dataset is
present.

1. Select `m5_poc_demo`.
2. Inspect the 2024 → 2025 → 2026 timeline and adjacent comparison states.
3. Review structural lineage events and the exact numeric trend chart/table.
4. Select an event or numeric `Evidence` action to open its M4 provenance drawer.
5. Optionally inspect stored validated pairwise AI results; unavailable AI never blocks the
   deterministic view.

The same deterministic payload is available directly:

```bash
curl --fail http://localhost:8000/api/temporal/families/m5_poc_demo
```

The demo dataset is generic local POC data and is not seeded automatically. If the local Docker
volume is recreated, rerun the M5 three-edition acceptance setup used for the development demo or
load any three READY same-family editions with adjacent READY comparisons.

## Health checks

- `GET /api/health` is process liveness and never queries a dependency.
- `GET /api/ready` checks PostgreSQL and returns HTTP 503 if it is unavailable.
- Redis and worker connectivity are checked independently.

```bash
curl --fail http://localhost:8000/api/health
curl --fail http://localhost:8000/api/ready
curl --fail http://localhost:5173/api/health
curl --fail http://localhost:5173/api/ready
docker compose exec redis redis-cli ping
docker compose exec worker celery -A corpusdelta.worker.celery_app:celery_app inspect ping
```

## Development checks

Backend source and frontend source are bind-mounted, so FastAPI and Vite reload changes without
an image rebuild. Rebuild when dependencies or a Dockerfile change.

```bash
docker compose run --rm backend uv run ruff check .
docker compose run --rm backend uv run ruff format --check .
docker compose run --rm backend uv run mypy src
docker compose run --rm backend uv run pytest tests/unit
docker compose run --rm -e RUN_INTEGRATION_TESTS=1 backend uv run pytest tests/integration
docker compose run --rm -e RUN_DOCLING_TESTS=1 worker uv run pytest tests/docling
docker compose run --rm -e RUN_OLLAMA_TESTS=1 backend uv run pytest -m ollama tests/ollama

docker compose run --rm frontend npm run lint
docker compose run --rm frontend npm run typecheck
docker compose run --rm frontend npm run build
```

The integration tests expect the migrated Compose PostgreSQL database. Confirm pgvector directly:

```bash
docker compose exec postgres psql -U corpusdelta -d corpusdelta \
  -c "SELECT extname FROM pg_extension WHERE extname = 'vector';"
```

## Database migrations

Migrations never run automatically during API or worker startup:

```bash
docker compose run --rm backend uv run alembic current
docker compose run --rm backend uv run alembic upgrade head
docker compose run --rm backend uv run alembic downgrade -1
```

The initial downgrade removes pgvector with `RESTRICT`; PostgreSQL will refuse it if future schema
objects still depend on the extension.

## Logs, shutdown, and troubleshooting

```bash
docker compose logs -f backend worker frontend
docker compose down
```

`docker compose down` preserves database and Redis volumes. To intentionally erase all local POC
data, use `docker compose down --volumes` only after confirming that the data is disposable.

- If a host port is occupied, change the matching value in `.env`.
- If source reload events are unreliable, restart the affected service; polling can be introduced
  later if the host filesystem requires it.
- Container-to-host Ollama uses `OLLAMA_BASE_URL=http://host.docker.internal:11434`. If requests
  fail, confirm Ollama is listening on an interface accessible to Docker and that
  `embeddinggemma` appears in `/api/tags`.
- Inspect service state with `docker compose ps` and startup failures with
  `docker compose logs --no-color <service>`.
