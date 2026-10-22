import os
import uuid
from datetime import UTC, datetime

import pytest

from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal, engine
from corpusdelta.models.document import Document, DocumentChunk, DocumentStatus
from corpusdelta.repositories.embeddings import EmbeddingRepository
from corpusdelta.services.embeddings import (
    OllamaEmbeddingClient,
    configuration_fingerprint,
    render_query_input,
)
from corpusdelta.services.indexing import DocumentEmbeddingService

pytestmark = pytest.mark.ollama


@pytest.fixture(autouse=True)
def require_ollama() -> None:
    if os.getenv("RUN_OLLAMA_TESTS") != "1":
        pytest.skip("Set RUN_OLLAMA_TESTS=1 to run real Ollama retrieval evaluation")


def add_fixture_document(title: str, text: str, year: int) -> tuple[uuid.UUID, uuid.UUID]:
    document_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    now = datetime.now(UTC)
    with SessionLocal.begin() as session:
        session.add(
            Document(
                id=document_id,
                title=title,
                family_key="retrieval_fixture",
                year=year,
                status=DocumentStatus.READY.value,
                original_filename="fixture.pdf",
                content_type="application/pdf",
                file_size_bytes=1,
                sha256=uuid.uuid4().hex + uuid.uuid4().hex,
                source_path=f"{document_id}/source.pdf",
                extracted_metadata={},
                processing_completed_at=now,
            )
        )
        session.add(
            DocumentChunk(
                id=chunk_id,
                document_id=document_id,
                ordinal=0,
                raw_text=text,
                contextualized_text=text,
                token_count=20,
                headings=[title],
                captions=[],
                page_numbers=[1],
                doc_item_refs=["#/texts/0"],
            )
        )
    return document_id, chunk_id


def test_real_embeddinggemma_retrieval_quality() -> None:
    fixtures = [
        add_fixture_document(
            "Systems Integration Findings",
            "The audit found incompatible message schemas between two internal record systems.",
            2024,
        ),
        add_fixture_document(
            "Energy Transition",
            "Grid-scale battery storage stabilizes electricity from intermittent renewable power.",
            2025,
        ),
        add_fixture_document(
            "Marine Biology",
            "Coral bleaching occurs when heat stress causes corals to expel symbiotic algae.",
            2026,
        ),
    ]
    settings = get_settings()
    try:
        for document_id, _ in fixtures:
            DocumentEmbeddingService(engine, SessionLocal, settings).process(document_id)

        client = OllamaEmbeddingClient(settings)
        model = client.resolve_model()
        config = configuration_fingerprint(settings, model)
        queries = [
            ("incompatible message schemas", fixtures[0][1], 1),
            ("systems could not exchange data correctly", fixtures[0][1], 3),
            ("technology that balances variable wind and solar supply", fixtures[1][1], 3),
        ]
        relevant_scores: list[float] = []
        with SessionLocal() as session:
            repository = EmbeddingRepository(session)
            for query, expected_chunk, maximum_rank in queries:
                vector = client.embed(
                    [render_query_input(settings, query=query)], model=model
                ).embeddings[0]
                results = repository.search(
                    query_embedding=vector,
                    config_fingerprint=config,
                    input_format_version=settings.embedding_input_format_version,
                    top_k=3,
                    document_ids=None,
                    family_key=None,
                    year=None,
                )
                rank = next(
                    index
                    for index, item in enumerate(results, 1)
                    if item.chunk_id == expected_chunk
                )
                assert rank <= maximum_rank
                relevant_scores.append(
                    next(item.similarity for item in results if item.chunk_id == expected_chunk)
                )
            irrelevant = client.embed(
                [render_query_input(settings, query="sourdough bread fermentation recipe")],
                model=model,
            ).embeddings[0]
            irrelevant_results = repository.search(
                query_embedding=irrelevant,
                config_fingerprint=config,
                input_format_version=settings.embedding_input_format_version,
                top_k=3,
                document_ids=None,
                family_key=None,
                year=None,
            )
            assert max(item.similarity for item in irrelevant_results) < min(relevant_scores)
        client.close()
    finally:
        with SessionLocal.begin() as session:
            for document_id, _ in fixtures:
                document = session.get(Document, document_id)
                if document is not None:
                    session.delete(document)
