import uuid
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from corpusdelta.core.config import Settings
from corpusdelta.models.document import (
    DocumentChunk,
    DocumentSection,
    DocumentStatus,
    DocumentTable,
    EmbeddingStatus,
)
from corpusdelta.repositories.documents import DocumentRepository
from corpusdelta.services.docling_adapter import DoclingDocumentParser
from corpusdelta.services.extraction import DocumentParser
from corpusdelta.services.storage import DocumentStorage


class TransientIngestionError(RuntimeError):
    pass


def advisory_key(document_id: uuid.UUID) -> int:
    value = document_id.int & ((1 << 63) - 1)
    return value


class IngestionService:
    def __init__(
        self,
        engine: Engine,
        session_factory: sessionmaker[Session],
        settings: Settings,
        parser: DocumentParser | None = None,
    ) -> None:
        self.engine = engine
        self.session_factory = session_factory
        self.settings = settings
        storage = DocumentStorage(
            Path(settings.document_storage_root),
            max_bytes=settings.max_upload_bytes,
            chunk_bytes=settings.upload_stream_chunk_bytes,
        )
        self.storage = storage
        self.parser = parser or DoclingDocumentParser(settings, storage)

    def process(self, document_id: uuid.UUID) -> None:
        key = advisory_key(document_id)
        with self.engine.connect() as lock_connection:
            acquired = lock_connection.scalar(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key}
            )
            if not acquired:
                # A concurrent duplicate delivery already owns this document. Acknowledging
                # this delivery avoids falsely exhausting retries while the owner proceeds.
                return
            try:
                self._process_locked(document_id)
            finally:
                lock_connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})

    def _process_locked(self, document_id: uuid.UUID) -> None:
        with self.session_factory() as session:
            repository = DocumentRepository(session)
            document = repository.get(document_id, for_update=True)
            if document is None:
                return
            if document.status == DocumentStatus.READY.value:
                return
            repository.mark_processing(document, uuid.uuid4())
            session.commit()
            title = document.title
            source_path = document.source_path

        parsed = self.parser.parse(document_id, title, source_path)

        with self.session_factory.begin() as session:
            repository = DocumentRepository(session)
            document = repository.get(document_id, for_update=True)
            if document is None or document.status == DocumentStatus.READY.value:
                return
            repository.replace_structures(document_id)
            for section in parsed.sections:
                session.add(
                    DocumentSection(
                        id=section.id,
                        document_id=document_id,
                        parent_section_id=section.parent_id,
                        ordinal=section.ordinal,
                        docling_ref=section.docling_ref,
                        title=section.title,
                        level=section.level,
                        text=section.text,
                        page_start=section.page_start,
                        page_end=section.page_end,
                        provenance=section.provenance,
                    )
                )
            for table in parsed.tables:
                session.add(
                    DocumentTable(
                        document_id=document_id,
                        ordinal=table.ordinal,
                        docling_ref=table.docling_ref,
                        caption=table.caption,
                        page_start=table.page_start,
                        page_end=table.page_end,
                        headers=table.headers,
                        structured_data=table.structured_data,
                        markdown=table.markdown,
                        provenance=table.provenance,
                        section_id=table.section_id,
                    )
                )
            for chunk in parsed.chunks:
                session.add(
                    DocumentChunk(
                        document_id=document_id,
                        section_id=chunk.section_id,
                        ordinal=chunk.ordinal,
                        raw_text=chunk.raw_text,
                        contextualized_text=chunk.contextualized_text,
                        token_count=chunk.token_count,
                        headings=chunk.headings,
                        captions=chunk.captions,
                        page_numbers=chunk.page_numbers,
                        doc_item_refs=chunk.doc_item_refs,
                    )
                )
            document.page_count = parsed.page_count
            document.extracted_metadata = parsed.metadata
            document.docling_path = parsed.docling_relative_path
            document.embedding_status = EmbeddingStatus.PENDING.value
            document.embedding_model = None
            document.embedding_model_digest = None
            document.embedding_dimension = None
            document.embedding_config_fingerprint = None
            document.embedding_task_id = None
            document.embedding_attempt_id = None
            document.embedding_error_message = None
            document.embedding_started_at = None
            document.embedding_completed_at = None
            repository.mark_ready(document)
