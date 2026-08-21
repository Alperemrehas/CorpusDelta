import logging
import random
import uuid
from datetime import UTC, datetime

from celery import Task
from sqlalchemy.exc import OperationalError

from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal, engine
from corpusdelta.models.interpretation import InterpretationStatus
from corpusdelta.repositories.interpretations import InterpretationRepository
from corpusdelta.services.analysis_lifecycle import (
    InterpretationAnalysisError,
    InterpretationAnalysisService,
)
from corpusdelta.services.analysis_llm import AnalysisLLMError, TransientAnalysisLLMError
from corpusdelta.services.analysis_packets import AnalysisPacketConstructionError
from corpusdelta.services.level1_interpretation import Level1InterpretationRejectedError
from corpusdelta.services.level2_synthesis import Level2SynthesisRejectedError
from corpusdelta.services.synthesis_inputs import SynthesisInputConstructionError
from corpusdelta.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


def mark_interpretation_failed(interpretation_id: uuid.UUID, message: str) -> None:
    with SessionLocal.begin() as session:
        repository = InterpretationRepository(session)
        interpretation = repository.get(interpretation_id, for_update=True)
        if interpretation is None or (
            interpretation.status == InterpretationStatus.READY.value and interpretation.is_current
        ):
            return
        interpretation.status = InterpretationStatus.FAILED.value
        interpretation.processing_phase = None
        interpretation.error_message = message
        interpretation.completed_at = datetime.now(UTC)
        for packet in repository.packets(interpretation_id):
            if packet.status == InterpretationStatus.PROCESSING.value:
                packet.status = InterpretationStatus.FAILED.value
                packet.error_message = message
                packet.completed_at = datetime.now(UTC)


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="corpusdelta.interpret_comparison",
    acks_late=True,
    reject_on_worker_lost=True,
)
def interpret_comparison(task: Task, interpretation_id: str) -> None:
    settings = get_settings()
    parsed_id = uuid.UUID(interpretation_id)
    try:
        InterpretationAnalysisService(engine, SessionLocal, settings).process(parsed_id)
    except (TransientAnalysisLLMError, OperationalError, OSError) as error:
        if task.request.retries < settings.celery_analysis_max_retries:
            base = settings.celery_analysis_retry_backoff_seconds * (2**task.request.retries)
            countdown = max(1, round(base * random.uniform(0.5, 1.5)))
            logger.warning("Transient AI interpretation failure for %s", parsed_id, exc_info=True)
            raise task.retry(
                exc=error,
                countdown=countdown,
                max_retries=settings.celery_analysis_max_retries,
            ) from error
        mark_interpretation_failed(parsed_id, "AI interpretation failed after retries")
    except (
        InterpretationAnalysisError,
        AnalysisPacketConstructionError,
        SynthesisInputConstructionError,
        Level1InterpretationRejectedError,
        Level2SynthesisRejectedError,
        AnalysisLLMError,
    ) as error:
        logger.exception("Terminal AI interpretation failure for %s", parsed_id)
        mark_interpretation_failed(parsed_id, str(error))
    except Exception:
        logger.exception("Unexpected AI interpretation failure for %s", parsed_id)
        mark_interpretation_failed(parsed_id, "AI interpretation failed")
