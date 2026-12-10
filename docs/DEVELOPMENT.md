# Development

Use the [Quick Start](../README.md#quick-start) for a fresh checkout. Run the
commands below from the repository root. The Compose build uses Python 3.12.11
and the backend's uv lockfile. The frontend image uses Node.js 22.20.0 and
installs dependencies with `npm ci` from the npm lockfile. The repository
defines no separate npm version requirement.

## Configuration and local models

The checked-in [.env.example](../.env.example) is the template for local Compose
configuration. Copy it to `.env` for a new installation. Keep local tokens
in that ignored file.

| Area | Settings |
| --- | --- |
| Database | `POSTGRES_*` and `DATABASE_URL`. If you change credentials, update the connection URL to match. |
| Job broker | `REDIS_PORT`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND`. The URLs use the Redis service name inside Compose. |
| App ports | `BACKEND_PORT` and `FRONTEND_PORT` map host ports. Leave `VITE_API_BASE_URL` empty to use Vite's same-origin API proxy. |
| Document processing | `DOCUMENT_STORAGE_ROOT`, upload limits, chunking, `CHUNK_TOKENIZER_MODEL`, and `HF_TOKEN`. Keep the storage root within the shared `/data` mount for the Compose setup. |
| Embeddings | `OLLAMA_BASE_URL`, `OLLAMA_EMBEDDING_MODEL`, the embedding dimension and input templates. Changes to the embedding configuration can require re-indexing. |
| Interpretation | `OLLAMA_ANALYSIS_MODEL`, timeouts, and worker settings. `AUTO_INTERPRET_COMPARISONS` controls automatic pairwise jobs. Ask can attempt optional wording independently and returns its brief if the analysis model is unavailable. |

The default embedding model is `embeddinggemma` and the default optional
analysis model is `gpt-oss:20b`. Pull them on the Ollama host as shown in the
Quick Start. For chunking, prepare the separate Hugging Face tokenizer
`google/embeddinggemma-300m` with the worker command in the Quick Start. The
worker keeps it in the named Hugging Face cache volume. First PDF processing
may also download Docling assets. These downloads have their own terms.
See [Ollama's gpt-oss model page](https://ollama.com/library/gpt-oss) and
[Third-party notices](../THIRD_PARTY_NOTICES.md).

Compose reaches host Ollama at `http://host.docker.internal:11434`. On
Docker Engine for Linux, Ollama may need to listen on an interface reachable
from the containers. Configure `OLLAMA_HOST` for the local setup and keep
Ollama on a trusted network. Set `OLLAMA_BASE_URL` if the address is different.
See the [Ollama configuration FAQ](https://docs.ollama.com/faq#how-do-i-configure-ollama-server).

## Running and troubleshooting

After the first setup, resume with `docker compose up --wait`. Source edits
typically reload via bind mounts. Rebuild after changing dependencies or a
Dockerfile. Apply new migrations explicitly.

```bash
docker compose run --rm backend uv run alembic current
docker compose run --rm backend uv run alembic upgrade head
docker compose ps
curl --fail http://localhost:8000/api/ready
curl --fail http://localhost:5173/api/ready
docker compose logs --tail=100 backend worker analysis-worker frontend
```

The readiness endpoint checks PostgreSQL. Worker, Redis, and Ollama failures
can still affect jobs or searches. If indexing stalls, check the worker logs
and verify the configured model is installed on the Ollama host with `ollama list`.
Use the host ports from `.env` if they differ from the defaults. To stop the
stack while keeping its named volumes, run `docker compose down`.

## Checks

Build the relevant service images first. Unit tests normally use test doubles
in place of Ollama. The frontend checks use the package scripts.

```bash
docker compose run --rm --no-deps backend uv run ruff check .
docker compose run --rm --no-deps backend uv run ruff format --check .
docker compose run --rm --no-deps backend uv run mypy src
docker compose run --rm --no-deps backend uv run pytest tests/unit
docker compose run --rm --no-deps frontend npm run lint
docker compose run --rm --no-deps frontend npm run typecheck
docker compose run --rm --no-deps frontend npm run build
```

Use a separate test database with current migrations for database and retrieval
tests. Prepare the tokenizer cache before the Docling smoke test and pull the
relevant Ollama models before model-backed checks.

```bash
docker compose run --rm -e RUN_INTEGRATION_TESTS=1 backend uv run pytest tests/integration
docker compose run --rm -e RUN_DOCLING_TESTS=1 worker uv run pytest tests/docling
docker compose run --rm -e RUN_OLLAMA_TESTS=1 backend uv run pytest tests/ollama
docker compose run --rm -e RUN_ANALYSIS_LLM_TESTS=1 backend uv run pytest tests/analysis_llm
```
