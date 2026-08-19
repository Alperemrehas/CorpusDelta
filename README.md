# CorpusDelta

CorpusDelta is a local-first proof of concept for comparing very large PDF reports with
source-traceable results. Milestone 2 adds asynchronous PDF ingestion with Docling while retaining
the FastAPI, PostgreSQL, Redis/Celery, and React foundation.

Ollama runs natively on the host. Milestone 1 records its base URL but does not connect to it.

## Prerequisites

- Docker Desktop or Docker Engine with Docker Compose
- `curl` for the optional command-line smoke checks
- Optional host tooling: Python 3.12 with `uv`, and Node.js 22 with npm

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
- Container-to-host Ollama uses `OLLAMA_BASE_URL=http://host.docker.internal:11434`. Ollama may need
  to listen on a host interface accessible to Docker in a future milestone.
- Inspect service state with `docker compose ps` and startup failures with
  `docker compose logs --no-color <service>`.
