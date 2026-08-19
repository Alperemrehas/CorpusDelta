import logging
import random
import uuid
from datetime import UTC, datetime

from celery import Task
from sqlalchemy.exc import OperationalError

from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal, engine
from corpusdelta.models.document import DocumentStatus, EmbeddingStatus
from corpusdelta.repositories.documents import DocumentRepository
from corpusdelta.services.embeddings import (
    EmbeddingConfigurationError,
    EmbeddingDimensionMismatchError,
    EmbeddingInputTooLargeError,
    EmbeddingModelUnavailableError,
    EmbeddingResponseError,
    TransientEmbeddingError,
)
from corpusdelta.services.indexing import DocumentEmbeddingService
from corpusdelta.worker.celery_app import celery_app

logger = logging.getLogger(__name__)

DETERMINISTIC_ERRORS = (
    EmbeddingConfigurationError,
    EmbeddingDimensionMismatchError,
    EmbeddingInputTooLargeError,
    EmbeddingModelUnavailableError,
    EmbeddingResponseError,
)


def mark_embedding_failure(document_id: uuid.UUID, message: str) -> None:
    with SessionLocal.begin() as session:
        document = DocumentRepository(session).get(document_id, for_update=True)
        if document is None or document.status != DocumentStatus.READY.value:
            return
        document.embedding_status = EmbeddingStatus.FAILED.value
        document.embedding_error_message = message
        document.embedding_completed_at = datetime.now(UTC)


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="corpusdelta.embed_document",
    acks_late=True,
    reject_on_worker_lost=True,
)
def embed_document(task: Task, document_id: str) -> None:
    settings = get_settings()
    parsed_id = uuid.UUID(document_id)
    try:
        DocumentEmbeddingService(engine, SessionLocal, settings).process(parsed_id)
    except DETERMINISTIC_ERRORS as error:
        logger.exception("Deterministic embedding failure for document %s", parsed_id)
        mark_embedding_failure(parsed_id, str(error))
    except (TransientEmbeddingError, OperationalError, OSError) as error:
        if task.request.retries < settings.celery_embedding_max_retries:
            base = settings.celery_embedding_retry_backoff_seconds * (2**task.request.retries)
            countdown = max(1, round(base * random.uniform(0.5, 1.5)))
            logger.warning(
                "Transient embedding failure for document %s; retrying",
                parsed_id,
                exc_info=True,
            )
            raise task.retry(
                exc=error,
                countdown=countdown,
                max_retries=settings.celery_embedding_max_retries,
            ) from error
        logger.exception("Embedding retries exhausted for document %s", parsed_id)
        mark_embedding_failure(parsed_id, "Embedding generation failed after retries")
    except Exception:
        logger.exception("Unexpected embedding failure for document %s", parsed_id)
        mark_embedding_failure(parsed_id, "Embedding generation failed")
