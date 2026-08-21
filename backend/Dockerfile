# syntax=docker/dockerfile:1.7

FROM ghcr.io/astral-sh/uv:0.11.32 AS uv

FROM python:3.12.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"
WORKDIR /app
COPY --from=uv /uv /uvx /bin/
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY alembic ./alembic
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

FROM base AS development
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen
CMD ["uv", "run", "uvicorn", "corpusdelta.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS worker
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
        libxcb1
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --extra ingestion --no-dev

FROM worker AS worker-development
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --extra ingestion
CMD ["uv", "run", "--extra", "ingestion", "celery", "-A", "corpusdelta.worker.celery_app:celery_app", "worker", "--loglevel=INFO"]

FROM base AS analysis-worker-development
CMD ["uv", "run", "--no-dev", "celery", "-A", "corpusdelta.worker.analysis_celery_app:celery_app", "worker", "--loglevel=INFO", "--queues=analysis", "--concurrency=1"]

FROM base AS production
CMD ["uvicorn", "corpusdelta.main:app", "--host", "0.0.0.0", "--port", "8000"]
