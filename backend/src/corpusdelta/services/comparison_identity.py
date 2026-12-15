import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from corpusdelta.core.config import Settings
from corpusdelta.models.document import (
    Document,
    DocumentChunk,
    DocumentSection,
    DocumentTable,
    EmbeddingStatus,
)
from corpusdelta.repositories.embeddings import EmbeddingRepository


def fingerprint(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def comparison_config_fingerprint(settings: Settings) -> str:
    return fingerprint(
        {
            "version": settings.comparison_algorithm_version,
            "numeric_item_identity_version": 2,
            "section_fuzzy": settings.section_fuzzy_similarity_threshold,
            "section_semantic": settings.section_semantic_similarity_threshold,
            "ambiguity_margin": settings.section_alignment_ambiguity_margin,
            "position_change": settings.section_position_change_threshold,
            "table_header": settings.table_header_similarity_threshold,
            "semantic_top_k": settings.comparison_semantic_top_k,
        }
    )


def semantic_index_current(session: Session, document: Document, settings: Settings) -> bool:
    if (
        document.embedding_status != EmbeddingStatus.READY.value
        or not document.embedding_config_fingerprint
        or not document.embedding_model_digest
        or document.embedding_dimension != settings.embedding_dimension
    ):
        return False
    repository = EmbeddingRepository(session)
    return repository.current_count(
        document.id,
        document.embedding_config_fingerprint,
        title=document.title,
        input_format_version=settings.embedding_input_format_version,
    ) == repository.total_count(document.id)


def document_snapshot_fingerprint(
    session: Session, document: Document, settings: Settings
) -> tuple[str, bool]:
    sections = list(
        session.scalars(
            select(DocumentSection)
            .where(DocumentSection.document_id == document.id)
            .order_by(DocumentSection.ordinal)
        )
    )
    tables = list(
        session.scalars(
            select(DocumentTable)
            .where(DocumentTable.document_id == document.id)
            .order_by(DocumentTable.ordinal)
        )
    )
    chunks = list(
        session.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.ordinal)
        )
    )
    semantic_current = semantic_index_current(session, document, settings)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "document": {
            "id": str(document.id),
            "title": document.title,
            "family_key": document.family_key,
            "year": document.year,
        },
        "sections": [
            {
                "id": str(item.id),
                "parent": str(item.parent_section_id) if item.parent_section_id else None,
                "ordinal": item.ordinal,
                "title": item.title,
                "level": item.level,
                "text": item.text,
                "pages": [item.page_start, item.page_end],
                "ref": item.docling_ref,
            }
            for item in sections
        ],
        "tables": [
            {
                "id": str(item.id),
                "section": str(item.section_id) if item.section_id else None,
                "ordinal": item.ordinal,
                "caption": item.caption,
                "headers": item.headers,
                "data": item.structured_data,
                "pages": [item.page_start, item.page_end],
                "ref": item.docling_ref,
            }
            for item in tables
        ],
        "chunks": [
            {
                "id": str(item.id),
                "section": str(item.section_id) if item.section_id else None,
                "ordinal": item.ordinal,
                "raw": item.raw_text,
                "contextualized": item.contextualized_text,
                "pages": item.page_numbers,
                "refs": item.doc_item_refs,
            }
            for item in chunks
        ],
        "semantic": {
            "current": semantic_current,
            "status": document.embedding_status,
            "config": document.embedding_config_fingerprint if semantic_current else None,
            "digest": document.embedding_model_digest if semantic_current else None,
            "dimension": document.embedding_dimension if semantic_current else None,
            "row_count": len(chunks) if semantic_current else 0,
        },
    }
    return fingerprint(payload), semantic_current
