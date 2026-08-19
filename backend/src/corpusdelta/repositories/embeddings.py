import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from corpusdelta.models.document import (
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentSection,
    EmbeddingStatus,
)
from corpusdelta.services.embeddings import source_fingerprint


@dataclass(frozen=True)
class ChunkCandidate:
    id: uuid.UUID
    contextualized_text: str
    source_fingerprint: str


@dataclass(frozen=True)
class SearchEvidence:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    family_key: str
    year: int
    section_id: uuid.UUID | None
    section_title: str | None
    raw_text: str
    contextualized_text: str
    page_numbers: list[int]
    headings: list[str]
    captions: list[str]
    doc_item_refs: list[str]
    similarity: float


class EmbeddingRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def matching_count(self, document_id: uuid.UUID, config_fingerprint: str) -> int:
        return (
            self.session.scalar(
                select(func.count())
                .select_from(ChunkEmbedding)
                .join(DocumentChunk)
                .where(
                    DocumentChunk.document_id == document_id,
                    ChunkEmbedding.embedding_config_fingerprint == config_fingerprint,
                )
            )
            or 0
        )

    def current_count(
        self,
        document_id: uuid.UUID,
        config_fingerprint: str,
        *,
        title: str,
        input_format_version: int,
    ) -> int:
        return sum(
            1
            for chunk, embedding in self.chunk_rows(document_id)
            if embedding is not None
            and embedding.embedding_config_fingerprint == config_fingerprint
            and embedding.source_fingerprint
            == source_fingerprint(
                title=title,
                contextualized_text=chunk.contextualized_text,
                version=input_format_version,
            )
        )

    def total_count(self, document_id: uuid.UUID) -> int:
        return (
            self.session.scalar(
                select(func.count())
                .select_from(DocumentChunk)
                .where(DocumentChunk.document_id == document_id)
            )
            or 0
        )

    def chunk_rows(
        self, document_id: uuid.UUID
    ) -> list[tuple[DocumentChunk, ChunkEmbedding | None]]:
        statement = (
            select(DocumentChunk, ChunkEmbedding)
            .outerjoin(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.ordinal)
        )
        return [(chunk, embedding) for chunk, embedding in self.session.execute(statement)]

    def upsert_batch(
        self,
        *,
        model: str,
        model_digest: str,
        dimension: int,
        config_fingerprint: str,
        candidates: Sequence[ChunkCandidate],
        vectors: Sequence[Sequence[float]],
    ) -> None:
        now = datetime.now(UTC)
        values = [
            {
                "chunk_id": candidate.id,
                "embedding": list(vector),
                "model": model,
                "model_digest": model_digest,
                "dimension": dimension,
                "source_fingerprint": candidate.source_fingerprint,
                "embedding_config_fingerprint": config_fingerprint,
                "embedded_at": now,
            }
            for candidate, vector in zip(candidates, vectors, strict=True)
        ]
        statement = insert(ChunkEmbedding).values(values)
        self.session.execute(
            statement.on_conflict_do_update(
                index_elements=[ChunkEmbedding.chunk_id],
                set_={
                    "embedding": statement.excluded.embedding,
                    "model": statement.excluded.model,
                    "model_digest": statement.excluded.model_digest,
                    "dimension": statement.excluded.dimension,
                    "source_fingerprint": statement.excluded.source_fingerprint,
                    "embedding_config_fingerprint": statement.excluded.embedding_config_fingerprint,
                    "embedded_at": statement.excluded.embedded_at,
                },
            )
        )

    def search(
        self,
        *,
        query_embedding: Sequence[float],
        config_fingerprint: str,
        input_format_version: int,
        top_k: int,
        document_ids: Sequence[uuid.UUID] | None,
        family_key: str | None,
        year: int | None,
    ) -> list[SearchEvidence]:
        distance = ChunkEmbedding.embedding.cosine_distance(list(query_embedding)).label("distance")
        filters = [
            Document.status == "READY",
            Document.embedding_status == EmbeddingStatus.READY.value,
            Document.embedding_config_fingerprint == config_fingerprint,
            ChunkEmbedding.embedding_config_fingerprint == config_fingerprint,
        ]
        if document_ids:
            filters.append(Document.id.in_(document_ids))
        if family_key is not None:
            filters.append(Document.family_key == family_key)
        if year is not None:
            filters.append(Document.year == year)
        statement = (
            select(DocumentChunk, Document, DocumentSection, ChunkEmbedding, distance)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .outerjoin(DocumentSection, DocumentSection.id == DocumentChunk.section_id)
            .where(*filters)
            .order_by(distance, DocumentChunk.id)
        )
        candidates = [
            SearchEvidence(
                chunk_id=chunk.id,
                document_id=document.id,
                document_title=document.title,
                family_key=document.family_key,
                year=document.year,
                section_id=section.id if section else None,
                section_title=section.title if section else None,
                raw_text=chunk.raw_text,
                contextualized_text=chunk.contextualized_text,
                page_numbers=chunk.page_numbers,
                headings=chunk.headings,
                captions=chunk.captions,
                doc_item_refs=chunk.doc_item_refs,
                similarity=1.0 - float(distance_value),
            )
            for chunk, document, section, embedding, distance_value in self.session.execute(
                statement
            )
            if embedding.source_fingerprint
            == source_fingerprint(
                title=document.title,
                contextualized_text=chunk.contextualized_text,
                version=input_format_version,
            )
        ]
        return candidates[:top_k]
