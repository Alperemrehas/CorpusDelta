import logging
import random
import uuid

from celery import Task
from sqlalchemy.exc import OperationalError

from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal, engine
from corpusdelta.models.document import DocumentStatus
from corpusdelta.repositories.documents import DocumentRepository
from corpusdelta.services.docling_adapter import DeterministicIngestionError
from corpusdelta.services.embedding_jobs import enqueue_embedding
from corpusdelta.services.ingestion import IngestionService, TransientIngestionError
from corpusdelta.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


def mark_terminal_failure(document_id: uuid.UUID, message: str) -> None:
    settings = get_settings()
    try:
        IngestionService(engine, SessionLocal, settings).storage.remove_derived_artifacts(
            document_id
        )
    except OSError:
        logger.warning(
            "Unable to remove derived artifacts for failed document %s",
            document_id,
            exc_info=True,
        )
    with SessionLocal.begin() as session:
        document = DocumentRepository(session).get(document_id, for_update=True)
        if document is None or document.status == DocumentStatus.READY.value:
            return
        DocumentRepository(session).mark_failed(document, message)


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="corpusdelta.ingest_document",
    acks_late=True,
    reject_on_worker_lost=True,
)
def ingest_document(task: Task, document_id: str) -> None:
    settings = get_settings()
    parsed_id = uuid.UUID(document_id)
    service = IngestionService(engine, SessionLocal, settings)
    try:
        service.process(parsed_id)
        with SessionLocal() as session:
            document = DocumentRepository(session).get(parsed_id)
            if (
                document is not None
                and document.status == DocumentStatus.READY.value
                and document.embedding_status == "PENDING"
                and not enqueue_embedding(document, session)
            ):
                logger.warning("Embedding publication failed for document %s", parsed_id)
    except DeterministicIngestionError as error:
        logger.exception("Deterministic ingestion failure for document %s", parsed_id)
        mark_terminal_failure(parsed_id, str(error))
    except (TransientIngestionError, OperationalError, OSError) as error:
        if task.request.retries < settings.celery_ingestion_max_retries:
            base_delay = settings.celery_ingestion_retry_backoff_seconds * (2**task.request.retries)
            countdown = max(1, round(base_delay * random.uniform(0.5, 1.5)))
            logger.warning(
                "Transient ingestion failure for document %s; retrying", parsed_id, exc_info=True
            )
            raise task.retry(
                exc=error,
                countdown=countdown,
                max_retries=settings.celery_ingestion_max_retries,
            ) from error
        logger.exception("Ingestion retries exhausted for document %s", parsed_id)
        mark_terminal_failure(parsed_id, "Document processing failed after retries")
    except Exception:
        logger.exception("Unexpected ingestion failure for document %s", parsed_id)
        mark_terminal_failure(parsed_id, "Document processing failed")
