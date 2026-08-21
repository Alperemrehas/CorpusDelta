import logging
import random
import uuid
from datetime import UTC, datetime

from celery import Task
from sqlalchemy.exc import OperationalError

from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal, engine
from corpusdelta.models.comparison import ComparisonStatus
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.services.analysis_jobs import InterpretationRequestError, request_interpretation
from corpusdelta.services.comparison_engine import (
    DeterministicComparisonError,
    TemporalComparisonService,
)
from corpusdelta.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


def mark_comparison_failed(comparison_id: uuid.UUID, message: str) -> None:
    with SessionLocal.begin() as session:
        comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
        if comparison is None or comparison.status == ComparisonStatus.READY.value:
            return
        comparison.status = ComparisonStatus.FAILED.value
        comparison.error_message = message
        comparison.completed_at = datetime.now(UTC)


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="corpusdelta.compare_temporal",
    acks_late=True,
    reject_on_worker_lost=True,
)
def compare_temporal(task: Task, comparison_id: str) -> None:
    settings = get_settings()
    parsed_id = uuid.UUID(comparison_id)
    try:
        TemporalComparisonService(engine, SessionLocal, settings).process(parsed_id)
    except DeterministicComparisonError as error:
        logger.exception("Deterministic comparison failure for %s", parsed_id)
        mark_comparison_failed(parsed_id, str(error))
        return
    except (OperationalError, OSError) as error:
        if task.request.retries < settings.celery_comparison_max_retries:
            base = settings.celery_comparison_retry_backoff_seconds * (2**task.request.retries)
            countdown = max(1, round(base * random.uniform(0.5, 1.5)))
            logger.warning("Transient comparison failure for %s", parsed_id, exc_info=True)
            raise task.retry(
                exc=error,
                countdown=countdown,
                max_retries=settings.celery_comparison_max_retries,
            ) from error
        mark_comparison_failed(parsed_id, "Comparison failed after retries")
        return
    except Exception:
        logger.exception("Unexpected comparison failure for %s", parsed_id)
        mark_comparison_failed(parsed_id, "Comparison failed")
        return

    if settings.auto_interpret_comparisons:
        try:
            request_interpretation(parsed_id, SessionLocal, settings)
        except InterpretationRequestError:
            logger.warning(
                "READY comparison %s could not create its automatic AI interpretation",
                parsed_id,
                exc_info=True,
            )
        except Exception:
            logger.exception(
                "Automatic AI interpretation dispatch failed for READY comparison %s",
                parsed_id,
            )
