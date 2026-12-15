import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError

from corpusdelta.api.dependencies import DatabaseSession
from corpusdelta.api.routes.documents import normalize_family_key
from corpusdelta.core.config import get_settings
from corpusdelta.models.comparison import (
    ChangeType,
    Comparison,
    ComparisonItemType,
    ComparisonStatus,
)
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.repositories.documents import DocumentRepository
from corpusdelta.schemas.comparison import (
    ComparisonCreate,
    ComparisonItemList,
    ComparisonItemResponse,
    ComparisonList,
    ComparisonResponse,
)
from corpusdelta.services.comparison_identity import (
    comparison_config_fingerprint,
    document_snapshot_fingerprint,
)
from corpusdelta.services.comparison_jobs import enqueue_comparison

router = APIRouter(prefix="/comparisons", tags=["comparisons"])


def require_comparison(session: DatabaseSession, comparison_id: uuid.UUID) -> Comparison:
    comparison = ComparisonRepository(session).get(comparison_id)
    if comparison is None:
        raise HTTPException(status_code=404, detail="Comparison not found")
    return comparison


def require_eligible_documents(
    session: DatabaseSession, request: ComparisonCreate
) -> tuple[Document, Document]:
    repository = DocumentRepository(session)
    first = repository.get(request.document_a_id)
    second = repository.get(request.document_b_id)
    if first is None or second is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if first.id == second.id:
        raise HTTPException(status_code=409, detail="Documents must be different records")
    if first.status != DocumentStatus.READY.value or second.status != DocumentStatus.READY.value:
        raise HTTPException(status_code=409, detail="Both documents must be ingestion READY")
    if first.family_key != second.family_key:
        raise HTTPException(status_code=409, detail="Cross-family comparison is not supported yet")
    if first.year == second.year:
        raise HTTPException(status_code=409, detail="Temporal comparison requires different years")
    return (first, second) if first.year < second.year else (second, first)


@router.post("", response_model=ComparisonResponse)
def create_comparison(
    request: ComparisonCreate, session: DatabaseSession, response: Response
) -> ComparisonResponse:
    settings = get_settings()
    source, target = require_eligible_documents(session, request)
    source_snapshot, source_semantic = document_snapshot_fingerprint(session, source, settings)
    target_snapshot, target_semantic = document_snapshot_fingerprint(session, target, settings)
    config = comparison_config_fingerprint(settings)
    repository = ComparisonRepository(session)
    existing = repository.find_identity(
        source_document_id=source.id,
        target_document_id=target.id,
        config_fingerprint=config,
        source_snapshot=source_snapshot,
        target_snapshot=target_snapshot,
    )
    if existing:
        if existing.status == ComparisonStatus.FAILED.value:
            raise HTTPException(status_code=409, detail="Retry the failed comparison explicitly")
        response.status_code = (
            status.HTTP_200_OK
            if existing.status == ComparisonStatus.READY.value
            else status.HTTP_202_ACCEPTED
        )
        return ComparisonResponse.model_validate(existing)
    available = source_semantic and target_semantic
    comparison = Comparison(
        source_document_id=source.id,
        target_document_id=target.id,
        algorithm_version=settings.comparison_algorithm_version,
        comparison_config_fingerprint=config,
        source_snapshot_fingerprint=source_snapshot,
        target_snapshot_fingerprint=target_snapshot,
        semantic_fallback_available=available,
        semantic_fallback_reason=None
        if available
        else "One or both semantic indexes are unavailable",
        summary={},
        metrics={},
    )
    session.add(comparison)
    try:
        session.commit()
        session.refresh(comparison)
    except IntegrityError:
        session.rollback()
        existing = repository.find_identity(
            source_document_id=source.id,
            target_document_id=target.id,
            config_fingerprint=config,
            source_snapshot=source_snapshot,
            target_snapshot=target_snapshot,
        )
        if existing is None:
            raise
        response.status_code = status.HTTP_202_ACCEPTED
        return ComparisonResponse.model_validate(existing)
    if not enqueue_comparison(comparison, session):
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Comparison remains pending but could not be enqueued",
                "id": str(comparison.id),
            },
        )
    response.status_code = status.HTTP_202_ACCEPTED
    session.refresh(comparison)
    return ComparisonResponse.model_validate(comparison)


@router.get("", response_model=ComparisonList)
def list_comparisons(
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    comparison_status: Annotated[str | None, Query(alias="status")] = None,
    document_id: uuid.UUID | None = None,
    comparison_type: str | None = None,
    family_key: str | None = None,
    year: Annotated[int | None, Query(ge=1000, le=9999)] = None,
) -> ComparisonList:
    if comparison_status and comparison_status not in {item.value for item in ComparisonStatus}:
        raise HTTPException(status_code=400, detail="Invalid comparison status")
    if comparison_type and comparison_type != "TEMPORAL":
        raise HTTPException(status_code=400, detail="Invalid comparison type")
    try:
        normalized_family = normalize_family_key(family_key) if family_key else None
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    items, total = ComparisonRepository(session).list_comparisons(
        offset=offset,
        limit=limit,
        status=comparison_status,
        document_id=document_id,
        comparison_type=comparison_type,
        family_key=normalized_family,
        year=year,
    )
    return ComparisonList(
        items=[ComparisonResponse.model_validate(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/{comparison_id}", response_model=ComparisonResponse)
def get_comparison(comparison_id: uuid.UUID, session: DatabaseSession) -> ComparisonResponse:
    return ComparisonResponse.model_validate(require_comparison(session, comparison_id))


@router.get("/{comparison_id}/status", response_model=ComparisonResponse)
def get_comparison_status(comparison_id: uuid.UUID, session: DatabaseSession) -> ComparisonResponse:
    return ComparisonResponse.model_validate(require_comparison(session, comparison_id))


@router.get("/{comparison_id}/items", response_model=ComparisonItemList)
def get_comparison_items(
    comparison_id: uuid.UUID,
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    item_type: str | None = None,
    change_type: str | None = None,
    alignment_method: str | None = None,
) -> ComparisonItemList:
    require_comparison(session, comparison_id)
    if item_type and item_type not in {item.value for item in ComparisonItemType}:
        raise HTTPException(status_code=400, detail="Invalid comparison item type")
    if change_type and change_type not in {item.value for item in ChangeType}:
        raise HTTPException(status_code=400, detail="Invalid comparison change type")
    items, total = ComparisonRepository(session).items(
        comparison_id,
        offset=offset,
        limit=limit,
        item_type=item_type,
        change_type=change_type,
        alignment_method=alignment_method,
    )
    return ComparisonItemList(
        items=[ComparisonItemResponse.model_validate(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.post("/{comparison_id}/process", response_model=ComparisonResponse)
def retry_comparison(
    comparison_id: uuid.UUID, session: DatabaseSession, response: Response
) -> ComparisonResponse:
    comparison = require_comparison(session, comparison_id)
    if comparison.status == ComparisonStatus.READY.value:
        return ComparisonResponse.model_validate(comparison)
    if comparison.comparison_config_fingerprint != comparison_config_fingerprint(get_settings()):
        raise HTTPException(
            status_code=409, detail="Comparison configuration has changed. Create a new comparison."
        )
    if comparison.status not in {ComparisonStatus.FAILED.value, ComparisonStatus.PENDING.value}:
        raise HTTPException(status_code=409, detail="Comparison is already processing")
    comparison.status = ComparisonStatus.PENDING.value
    comparison.error_message = None
    comparison.completed_at = None
    session.commit()
    if not enqueue_comparison(comparison, session):
        raise HTTPException(
            status_code=503, detail="Comparison remains pending but could not be enqueued"
        )
    response.status_code = status.HTTP_202_ACCEPTED
    session.refresh(comparison)
    return ComparisonResponse.model_validate(comparison)
