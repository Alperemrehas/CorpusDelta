import re
import uuid
from pathlib import Path
from typing import Annotated

from celery.exceptions import CeleryError
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import JSONResponse, Response
from kombu.exceptions import KombuError
from sqlalchemy.exc import IntegrityError

from corpusdelta.api.dependencies import DatabaseSession
from corpusdelta.core.config import get_settings
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.repositories.documents import DocumentRepository
from corpusdelta.schemas.document import (
    DocumentDetail,
    DocumentList,
    DocumentStatusResponse,
    DocumentSummary,
)
from corpusdelta.services.storage import (
    DocumentStorage,
    UploadTooLargeError,
    UploadValidationError,
)
from corpusdelta.worker.celery_app import celery_app

router = APIRouter(prefix="/documents", tags=["documents"])
FAMILY_KEY_PATTERN = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
ALLOWED_CONTENT_TYPES = {"application/pdf", "application/octet-stream"}


def normalize_family_key(value: str) -> str:
    normalized = value.strip().lower()
    if not FAMILY_KEY_PATTERN.fullmatch(normalized):
        raise ValueError("family_key must be a lowercase underscore slug")
    return normalized


def validate_upload_metadata(
    file: UploadFile, title: str, family_key: str, year: int
) -> tuple[str, str]:
    normalized_title = title.strip()
    if not normalized_title or len(normalized_title) > 500:
        raise ValueError("title must contain between 1 and 500 characters")
    if not 1000 <= year <= 9999:
        raise ValueError("year must contain four digits")
    filename = file.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise UploadValidationError("filename must end in .pdf")
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise UploadValidationError("file must use a PDF content type")
    return normalized_title, normalize_family_key(family_key)


def enqueue_document(document: Document, session: DatabaseSession) -> bool:
    try:
        task = celery_app.send_task("corpusdelta.ingest_document", args=[str(document.id)])
    except (CeleryError, KombuError, OSError):
        return False
    document.celery_task_id = task.id
    session.commit()
    return True


@router.post("", response_model=DocumentSummary, status_code=status.HTTP_202_ACCEPTED)
def upload_document(
    session: DatabaseSession,
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form()],
    family_key: Annotated[str, Form()],
    year: Annotated[int, Form()],
) -> DocumentSummary | JSONResponse:
    settings = get_settings()
    try:
        normalized_title, normalized_family = validate_upload_metadata(
            file, title, family_key, year
        )
    except UploadValidationError as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    document_id = uuid.uuid4()
    storage = DocumentStorage(
        root=Path(settings.document_storage_root),
        max_bytes=settings.max_upload_bytes,
        chunk_bytes=settings.upload_stream_chunk_bytes,
    )
    try:
        stored = storage.store_pdf(document_id, file.file)
    except UploadTooLargeError as error:
        raise HTTPException(status_code=413, detail=str(error)) from error
    except UploadValidationError as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    finally:
        file.file.close()

    document = Document(
        id=document_id,
        title=normalized_title,
        family_key=normalized_family,
        year=year,
        original_filename=(file.filename or "document.pdf")[-255:],
        content_type=file.content_type or "application/pdf",
        file_size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        source_path=stored.relative_path,
        extracted_metadata={},
    )
    try:
        DocumentRepository(session).add(document)
        session.commit()
        session.refresh(document)
    except IntegrityError as error:
        session.rollback()
        storage.remove_document(document_id)
        raise HTTPException(
            status_code=409,
            detail="This PDF is already active for the supplied family and year",
        ) from error

    if not enqueue_document(document, session):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Document stored but processing could not be enqueued",
                "document_id": str(document.id),
                "status": document.status,
            },
        )
    session.refresh(document)
    return DocumentSummary.model_validate(document)


@router.get("", response_model=DocumentList)
def list_documents(
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    document_status: Annotated[str | None, Query(alias="status")] = None,
    family_key: str | None = None,
    year: int | None = None,
) -> DocumentList:
    if document_status is not None and document_status not in {
        item.value for item in DocumentStatus
    }:
        raise HTTPException(status_code=400, detail="Invalid document status")
    try:
        normalized_family = normalize_family_key(family_key) if family_key else None
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    items, total = DocumentRepository(session).list(
        offset=offset,
        limit=limit,
        status=document_status,
        family_key=normalized_family,
        year=year,
    )
    return DocumentList(
        items=[DocumentSummary.model_validate(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )


def require_document(repository: DocumentRepository, document_id: uuid.UUID) -> Document:
    document = repository.get(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: uuid.UUID, session: DatabaseSession) -> DocumentDetail:
    repository = DocumentRepository(session)
    document = require_document(repository, document_id)
    counts = repository.counts(document_id)
    return DocumentDetail(
        **DocumentSummary.model_validate(document).model_dump(),
        original_filename=document.original_filename,
        error_message=document.error_message,
        processing_started_at=document.processing_started_at,
        processing_completed_at=document.processing_completed_at,
        section_count=counts.sections,
        table_count=counts.tables,
        chunk_count=counts.chunks,
    )


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
def get_document_status(document_id: uuid.UUID, session: DatabaseSession) -> DocumentStatusResponse:
    document = require_document(DocumentRepository(session), document_id)
    return DocumentStatusResponse(
        id=document.id,
        status=document.status,  # type: ignore[arg-type]
        error_message=document.error_message,
        updated_at=document.updated_at,
    )


@router.post("/{document_id}/process", response_model=DocumentSummary, status_code=202)
def process_document(
    document_id: uuid.UUID, session: DatabaseSession
) -> DocumentSummary | JSONResponse:
    repository = DocumentRepository(session)
    document = require_document(repository, document_id)
    if document.status == DocumentStatus.FAILED.value:
        repository.reset_for_retry(document)
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="An active duplicate prevents retrying this document",
            ) from error
    elif document.status != DocumentStatus.UPLOADED.value:
        raise HTTPException(
            status_code=409, detail="Document cannot be enqueued in its current state"
        )
    if not enqueue_document(document, session):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Document remains uploaded but processing could not be enqueued",
                "document_id": str(document.id),
                "status": document.status,
            },
        )
    session.refresh(document)
    return DocumentSummary.model_validate(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_failed_document(document_id: uuid.UUID, session: DatabaseSession) -> Response:
    document = require_document(DocumentRepository(session), document_id)
    if document.status != DocumentStatus.FAILED.value:
        raise HTTPException(status_code=409, detail="Only failed documents can be removed")

    session.delete(document)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Document cannot be removed because retained results still reference it",
        ) from error

    settings = get_settings()
    DocumentStorage(
        root=Path(settings.document_storage_root),
        max_bytes=settings.max_upload_bytes,
        chunk_bytes=settings.upload_stream_chunk_bytes,
    ).remove_document(document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
