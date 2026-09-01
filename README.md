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

## Start CorpusDelta

Run Compose commands from the repository root so Docker consistently uses the `corpusdelta`
project, its existing containers, and its persistent volumes:

```bash
cd /path/to/CorpusDelta
```

### Normal startup (including after a laptop restart)

Docker containers may stop when Docker Desktop or the laptop restarts. This starts every existing
CorpusDelta service and reuses its database, uploaded documents, model cache, and other named
volumes:

```bash
docker compose up -d
docker compose ps
curl --fail http://localhost:8000/api/ready
curl --fail http://localhost:5173/api/ready
```

Open <http://localhost:5173>. `docker compose up -d` is safe to run repeatedly: it starts stopped
containers and recreates only services whose image or configuration changed. It does not delete
named-volume data.

If a service does not become healthy:

```bash
docker compose ps -a
docker compose logs --no-color --tail=100 <service>
docker compose restart <service>
```

Service names are `postgres`, `redis`, `backend`, `worker`, `analysis-worker`, and `frontend`.

If containers are running but `/api/ready` returns 503 after Docker restarts, inspect the backend
log. A message such as `failed to resolve host 'postgres'` means an old container did not rejoin the
Compose network. Recreate only the disconnected service; its named volume is preserved:

```bash
docker compose logs --no-color --tail=100 backend
docker compose up -d --force-recreate postgres
docker compose up -d
curl --fail http://localhost:8000/api/ready
```

### First-time setup only

Create `.env` only when it does not exist. Never overwrite an existing `.env`, because it contains
local configuration and may contain `HF_TOKEN`:

```bash
test -f .env || cp .env.example .env
```

Review `.env`, accept any required Hugging Face model terms, and set `HF_TOKEN` there when the
configured tokenizer model is gated. Then run these commands in order:

```bash
docker compose build
docker compose up -d postgres redis
docker compose run --rm backend uv run alembic upgrade head
docker compose run --rm worker \
  python -m corpusdelta.worker.prepare_tokenizer_cache
docker compose up -d
docker compose ps
curl --fail http://localhost:8000/api/ready
curl --fail http://localhost:5173/api/ready
```

Chunk boundaries use `google/embeddinggemma-300m` with a configurable 1536-token limit. The
checked-in `.env.example` contains only an empty token placeholder. Keep the real token in `.env`;
do not place it in source files, Compose configuration, build arguments, or image layers. The
worker reuses the `huggingface_cache` volume after the cache is prepared.

Prepare the host-native embedding model separately:

```bash
ollama pull embeddinggemma
curl --fail http://localhost:11434/api/tags
```

The API documentation is available at <http://localhost:8000/docs>. The backend intentionally
depends only on PostgreSQL. The Celery worker depends on PostgreSQL and Redis, so Redis failure does
not make the HTTP API unavailable.

### Rebuild after dependency or Dockerfile changes

```bash
docker compose build
docker compose run --rm backend uv run alembic upgrade head
docker compose up -d
docker compose ps
```

Source-only backend and frontend edits normally reload through bind mounts and do not require a
rebuild.

### If another Compose project was created accidentally

Inspect projects before changing anything:

```bash
docker compose ls --all
docker compose ps -a
```

The expected project is `corpusdelta`, using this repository's `docker-compose.yml`. Return to this
repository root and run `docker compose up -d`. Do not delete containers or volumes while deciding
which project owns the data. A differently named Compose project has different volume names and
can look like an empty installation even while the original `corpusdelta` data remains intact.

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
