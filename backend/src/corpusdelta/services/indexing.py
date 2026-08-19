import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from corpusdelta.core.config import Settings
from corpusdelta.models.document import DocumentStatus, EmbeddingStatus
from corpusdelta.repositories.documents import DocumentRepository
from corpusdelta.repositories.embeddings import ChunkCandidate, EmbeddingRepository
from corpusdelta.services.embeddings import (
    EmbeddingBatch,
    OllamaEmbeddingClient,
    ResolvedModel,
    configuration_fingerprint,
    render_document_input,
    source_fingerprint,
)


class EmbeddingClient(Protocol):
    def resolve_model(self) -> ResolvedModel: ...

    def embed(self, texts: Sequence[str], *, model: ResolvedModel) -> EmbeddingBatch: ...


def embedding_advisory_key(document_id: uuid.UUID) -> int:
    return (document_id.int ^ 0x454D42454444494E) & ((1 << 63) - 1)


class DocumentEmbeddingService:
    def __init__(
        self,
        engine: Engine,
        session_factory: sessionmaker[Session],
        settings: Settings,
        client: EmbeddingClient | None = None,
    ) -> None:
        self.engine = engine
        self.session_factory = session_factory
        self.settings = settings
        self.client = client or OllamaEmbeddingClient(settings)

    def process(self, document_id: uuid.UUID) -> None:
        with self.engine.connect() as lock_connection:
            acquired = lock_connection.scalar(
                text("SELECT pg_try_advisory_lock(:key)"),
                {"key": embedding_advisory_key(document_id)},
            )
            if not acquired:
                return
            try:
                self._process_locked(document_id)
            finally:
                lock_connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"),
                    {"key": embedding_advisory_key(document_id)},
                )

    def _process_locked(self, document_id: uuid.UUID) -> None:
        model = self.client.resolve_model()
        config_fingerprint = configuration_fingerprint(self.settings, model)
        with self.session_factory.begin() as session:
            document = DocumentRepository(session).get(document_id, for_update=True)
            if document is None or document.status != DocumentStatus.READY.value:
                return
            embedding_repository = EmbeddingRepository(session)
            total = embedding_repository.total_count(document_id)
            matching = embedding_repository.current_count(
                document_id,
                config_fingerprint,
                title=document.title,
                input_format_version=self.settings.embedding_input_format_version,
            )
            if (
                document.embedding_status == EmbeddingStatus.READY.value
                and document.embedding_config_fingerprint == config_fingerprint
                and matching == total
            ):
                return
            document.embedding_status = EmbeddingStatus.PROCESSING.value
            document.embedding_attempt_id = uuid.uuid4()
            document.embedding_started_at = datetime.now(UTC)
            document.embedding_completed_at = None
            document.embedding_error_message = None
            title = document.title

        with self.session_factory() as session:
            rows = EmbeddingRepository(session).chunk_rows(document_id)
            candidates: list[ChunkCandidate] = []
            for chunk, current in rows:
                fingerprint = source_fingerprint(
                    title=title,
                    contextualized_text=chunk.contextualized_text,
                    version=self.settings.embedding_input_format_version,
                )
                if (
                    current is not None
                    and current.model == model.canonical_name
                    and current.model_digest == model.digest
                    and current.dimension == self.settings.embedding_dimension
                    and current.source_fingerprint == fingerprint
                    and current.embedding_config_fingerprint == config_fingerprint
                ):
                    continue
                candidates.append(
                    ChunkCandidate(
                        id=chunk.id,
                        contextualized_text=chunk.contextualized_text,
                        source_fingerprint=fingerprint,
                    )
                )

        for offset in range(0, len(candidates), self.settings.embedding_batch_size):
            batch = candidates[offset : offset + self.settings.embedding_batch_size]
            inputs = [
                render_document_input(
                    self.settings, title=title, text=candidate.contextualized_text
                )
                for candidate in batch
            ]
            result = self.client.embed(inputs, model=model)
            with self.session_factory.begin() as session:
                EmbeddingRepository(session).upsert_batch(
                    model=model.canonical_name,
                    model_digest=model.digest,
                    dimension=self.settings.embedding_dimension,
                    config_fingerprint=config_fingerprint,
                    candidates=batch,
                    vectors=result.embeddings,
                )

        with self.session_factory.begin() as session:
            document = DocumentRepository(session).get(document_id, for_update=True)
            if document is None or document.status != DocumentStatus.READY.value:
                return
            repository = EmbeddingRepository(session)
            if repository.current_count(
                document_id,
                config_fingerprint,
                title=document.title,
                input_format_version=self.settings.embedding_input_format_version,
            ) != repository.total_count(document_id):
                raise RuntimeError("Embedding completeness validation failed")
            document.embedding_status = EmbeddingStatus.READY.value
            document.embedding_model = model.canonical_name
            document.embedding_model_digest = model.digest
            document.embedding_dimension = self.settings.embedding_dimension
            document.embedding_config_fingerprint = config_fingerprint
            document.embedding_error_message = None
            document.embedding_completed_at = datetime.now(UTC)
