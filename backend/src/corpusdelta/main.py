from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy.exc import SQLAlchemyError

from corpusdelta.api.routes.ask import router as ask_router
from corpusdelta.api.routes.comparisons import router as comparisons_router
from corpusdelta.api.routes.documents import router as documents_router
from corpusdelta.api.routes.embeddings import router as embeddings_router
from corpusdelta.api.routes.health import database_unavailable_response, router
from corpusdelta.api.routes.interpretations import router as interpretations_router
from corpusdelta.api.routes.temporal import router as temporal_router
from corpusdelta.core.config import get_settings
from corpusdelta.core.logging import configure_logging
from corpusdelta.db.session import engine


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(title="CorpusDelta API", version="0.1.0", lifespan=lifespan)
    app.include_router(router, prefix="/api")
    app.include_router(documents_router, prefix="/api")
    app.include_router(embeddings_router, prefix="/api")
    app.include_router(comparisons_router, prefix="/api")
    app.include_router(interpretations_router, prefix="/api")
    app.include_router(temporal_router, prefix="/api")
    app.include_router(ask_router, prefix="/api")

    @app.exception_handler(SQLAlchemyError)
    def handle_database_error(_: Request, error: SQLAlchemyError) -> Response:
        readiness_response = database_unavailable_response(error)
        return Response(
            content=readiness_response.model_dump_json(),
            status_code=503,
            media_type="application/json",
        )

    return app


app = create_app()
