import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from corpusdelta.models.document import (
    Document,
    DocumentChunk,
    DocumentSection,
    DocumentStatus,
    DocumentTable,
)


@dataclass(frozen=True)
class DocumentCounts:
    sections: int
    tables: int
    chunks: int


class DocumentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, document: Document) -> Document:
        self.session.add(document)
        self.session.flush()
        return document

    def get(self, document_id: uuid.UUID, *, for_update: bool = False) -> Document | None:
        statement = select(Document).where(Document.id == document_id)
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def list(
        self,
        *,
        offset: int,
        limit: int,
        status: str | None,
        family_key: str | None,
        year: int | None,
    ) -> tuple[list[Document], int]:
        filters = []
        if status is not None:
            filters.append(Document.status == status)
        if family_key is not None:
            filters.append(Document.family_key == family_key)
        if year is not None:
            filters.append(Document.year == year)
        items = list(
            self.session.scalars(
                select(Document)
                .where(*filters)
                .order_by(Document.created_at.desc(), Document.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        total = self.session.scalar(select(func.count()).select_from(Document).where(*filters)) or 0
        return items, total

    def counts(self, document_id: uuid.UUID) -> DocumentCounts:
        return DocumentCounts(
            sections=self._count(DocumentSection, document_id),
            tables=self._count(DocumentTable, document_id),
            chunks=self._count(DocumentChunk, document_id),
        )

    def _count(
        self, model: type[DocumentSection | DocumentTable | DocumentChunk], document_id: uuid.UUID
    ) -> int:
        return (
            self.session.scalar(
                select(func.count()).select_from(model).where(model.document_id == document_id)
            )
            or 0
        )

    def replace_structures(self, document_id: uuid.UUID) -> None:
        self.session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        self.session.execute(delete(DocumentTable).where(DocumentTable.document_id == document_id))
        self.session.execute(
            delete(DocumentSection).where(DocumentSection.document_id == document_id)
        )

    def mark_processing(self, document: Document, attempt_id: uuid.UUID) -> None:
        document.status = DocumentStatus.PROCESSING.value
        document.processing_attempt_id = attempt_id
        document.processing_started_at = datetime.now(UTC)
        document.processing_completed_at = None
        document.error_message = None

    def mark_ready(self, document: Document) -> None:
        document.status = DocumentStatus.READY.value
        document.error_message = None
        document.processing_completed_at = datetime.now(UTC)

    def mark_failed(self, document: Document, message: str) -> None:
        document.status = DocumentStatus.FAILED.value
        document.error_message = message
        document.processing_completed_at = datetime.now(UTC)

    def reset_for_retry(self, document: Document) -> None:
        document.status = DocumentStatus.UPLOADED.value
        document.error_message = None
        document.processing_attempt_id = None
        document.processing_started_at = None
        document.processing_completed_at = None
