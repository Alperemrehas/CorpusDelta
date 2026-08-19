import uuid

from fastapi import APIRouter, HTTPException, Response, status

from corpusdelta.api.dependencies import DatabaseSession
from corpusdelta.api.routes.documents import normalize_family_key, require_document
from corpusdelta.core.config import get_settings
from corpusdelta.models.document import DocumentStatus, EmbeddingStatus
from corpusdelta.repositories.documents import DocumentRepository
from corpusdelta.repositories.embeddings import EmbeddingRepository
from corpusdelta.schemas.embedding import (
    EmbeddingStatusResponse,
    SearchRequest,
    SearchResponse,
    SearchResult,
)
from corpusdelta.services.embedding_jobs import enqueue_embedding
from corpusdelta.services.embeddings import (
    EmbeddingError,
    OllamaEmbeddingClient,
    TransientEmbeddingError,
    configuration_fingerprint,
    render_query_input,
)

router = APIRouter(tags=["embeddings"])


def unavailable(error: EmbeddingError) -> HTTPException:
    status_code = 503 if isinstance(error, TransientEmbeddingError) else 409
    return HTTPException(status_code=status_code, detail=str(error))


def current_embedding_status(
    document_id: uuid.UUID, session: DatabaseSession
) -> EmbeddingStatusResponse:
    settings = get_settings()
    document = require_document(DocumentRepository(session), document_id)
    client = OllamaEmbeddingClient(settings)
    try:
        model = client.resolve_model()
    except EmbeddingError as error:
        raise unavailable(error) from error
    finally:
        client.close()
    fingerprint = configuration_fingerprint(settings, model)
    repository = EmbeddingRepository(session)
    total = repository.total_count(document_id)
    embedded = repository.current_count(
        document_id,
        fingerprint,
        title=document.title,
        input_format_version=settings.embedding_input_format_version,
    )
    is_current = (
        document.embedding_status == EmbeddingStatus.READY.value
        and document.embedding_config_fingerprint == fingerprint
        and embedded == total
    )
    return EmbeddingStatusResponse(
        document_id=document.id,
        status=document.embedding_status,  # type: ignore[arg-type]
        is_current=is_current,
        model=document.embedding_model,
        model_digest=document.embedding_model_digest,
        current_model_digest=model.digest,
        dimension=document.embedding_dimension,
        embedded_chunks=embedded,
        total_chunks=total,
        error_message=document.embedding_error_message,
        started_at=document.embedding_started_at,
        completed_at=document.embedding_completed_at,
    )


@router.get("/documents/{document_id}/embeddings/status", response_model=EmbeddingStatusResponse)
def get_embedding_status(
    document_id: uuid.UUID, session: DatabaseSession
) -> EmbeddingStatusResponse:
    return current_embedding_status(document_id, session)


@router.post("/documents/{document_id}/embeddings", response_model=EmbeddingStatusResponse)
def create_embeddings(
    document_id: uuid.UUID, session: DatabaseSession, response: Response
) -> EmbeddingStatusResponse:
    repository = DocumentRepository(session)
    document = require_document(repository, document_id)
    if document.status != DocumentStatus.READY.value:
        raise HTTPException(status_code=409, detail="Document ingestion is not ready")
    current = current_embedding_status(document_id, session)
    if current.is_current:
        return current
    document.embedding_status = EmbeddingStatus.PENDING.value
    document.embedding_error_message = None
    document.embedding_completed_at = None
    session.commit()
    if not enqueue_embedding(document, session):
        raise HTTPException(
            status_code=503,
            detail="Document remains pending but embedding could not be enqueued",
        )
    response.status_code = status.HTTP_202_ACCEPTED
    return current_embedding_status(document_id, session)


@router.post("/search", response_model=SearchResponse)
def search(request: SearchRequest, session: DatabaseSession) -> SearchResponse:
    settings = get_settings()
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="query cannot be blank")
    family_key: str | None = None
    if request.family_key is not None:
        try:
            family_key = normalize_family_key(request.family_key)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    client = OllamaEmbeddingClient(settings)
    try:
        model = client.resolve_model()
        prepared = render_query_input(settings, query=query)
        query_embedding = client.embed([prepared], model=model).embeddings[0]
    except EmbeddingError as error:
        raise unavailable(error) from error
    finally:
        client.close()
    fingerprint = configuration_fingerprint(settings, model)
    evidence = EmbeddingRepository(session).search(
        query_embedding=query_embedding,
        config_fingerprint=fingerprint,
        input_format_version=settings.embedding_input_format_version,
        top_k=request.top_k,
        document_ids=request.document_ids,
        family_key=family_key,
        year=request.year,
    )
    return SearchResponse(
        query=query,
        model=model.canonical_name,
        model_digest=model.digest,
        results=[
            SearchResult(rank=rank, **item.__dict__) for rank, item in enumerate(evidence, start=1)
        ],
    )
