import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from celery.exceptions import CeleryError
from kombu.exceptions import KombuError
from sqlalchemy.orm import Session, sessionmaker

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import ComparisonStatus
from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationStatus
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.repositories.interpretations import InterpretationRepository
from corpusdelta.services.interpretation_identity import (
    deterministic_interpretation_input_fingerprint,
    requested_interpretation_configuration,
    requested_interpretation_fingerprint,
)


class InterpretationRequestError(RuntimeError):
    pass


@dataclass(frozen=True)
class InterpretationRequestResult:
    interpretation_id: uuid.UUID
    status: str
    created: bool
    enqueued: bool
    reused_current: bool


def ensure_interpretation_candidate(
    session: Session,
    comparison_id: uuid.UUID,
    settings: Settings,
    *,
    force: bool = False,
) -> tuple[ComparisonInterpretation, bool, bool]:
    """Return (interpretation, created, reused_current) under a comparison row lock."""

    comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
    if comparison is None:
        raise InterpretationRequestError("Comparison not found")
    if comparison.status != ComparisonStatus.READY.value:
        raise InterpretationRequestError("AI interpretation requires a READY comparison")

    repository = InterpretationRepository(session)
    active = repository.active_candidate_for_comparison(comparison_id, for_update=True)
    if active is not None:
        return active, False, False

    deterministic_fingerprint = deterministic_interpretation_input_fingerprint(comparison)
    request_fingerprint = requested_interpretation_fingerprint(settings)
    current = repository.current_for_comparison(comparison_id, for_update=True)
    if (
        current is not None
        and not force
        and current.deterministic_input_fingerprint == deterministic_fingerprint
        and current.configuration.get("request_fingerprint") == request_fingerprint
    ):
        return current, False, True

    configuration = requested_interpretation_configuration(settings)
    configuration["request_fingerprint"] = request_fingerprint
    candidate = ComparisonInterpretation(
        comparison_id=comparison.id,
        is_current=False,
        supersedes_interpretation_id=current.id if current is not None else None,
        status=InterpretationStatus.PENDING.value,
        processing_phase=None,
        deterministic_input_fingerprint=deterministic_fingerprint,
        interpretation_config_fingerprint=request_fingerprint,
        requested_model=settings.ollama_analysis_model,
        prompt_contract_version=settings.analysis_prompt_version,
        output_schema_version=settings.analysis_schema_version,
        packet_format_version=settings.analysis_packet_format_version,
        selection_version=settings.analysis_selection_version,
        temperature=settings.analysis_temperature,
        thinking_level=settings.analysis_think_level,
        configuration=configuration,
        synthesis={},
        metrics={},
    )
    session.add(candidate)
    session.flush()
    return candidate, True, False


def request_interpretation(
    comparison_id: uuid.UUID,
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    force: bool = False,
) -> InterpretationRequestResult:
    """Create/reuse a candidate, commit it, then safely dispatch the analysis task."""

    with session_factory.begin() as session:
        interpretation, created, reused_current = ensure_interpretation_candidate(
            session, comparison_id, settings, force=force
        )
        interpretation_id = interpretation.id
        status = interpretation.status
        should_enqueue = (
            not reused_current
            and interpretation.status == InterpretationStatus.PENDING.value
            and interpretation.celery_task_id is None
        )

    if not should_enqueue:
        return InterpretationRequestResult(
            interpretation_id=interpretation_id,
            status=status,
            created=created,
            enqueued=False,
            reused_current=reused_current,
        )

    return _publish_interpretation(
        interpretation_id,
        session_factory,
        settings,
        created=created,
    )


def retry_interpretation(
    comparison_id: uuid.UUID,
    session_factory: sessionmaker[Session],
    settings: Settings,
) -> InterpretationRequestResult:
    """Explicitly resume a recoverable PENDING/FAILED candidate and republish its task."""

    with session_factory.begin() as session:
        comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
        if comparison is None:
            raise InterpretationRequestError("Comparison not found")
        if comparison.status != ComparisonStatus.READY.value:
            raise InterpretationRequestError("AI interpretation requires a READY comparison")

        repository = InterpretationRepository(session)
        current = repository.current_for_comparison(comparison_id, for_update=True)
        active = repository.active_candidate_for_comparison(comparison_id, for_update=True)
        if active is not None and active.status == InterpretationStatus.PROCESSING.value:
            raise InterpretationRequestError("AI interpretation is already processing")

        candidate = active
        if candidate is None:
            candidate = repository.latest_candidate_for_comparison(
                comparison_id,
                current_id=current.id if current is not None else None,
                for_update=True,
            )

        deterministic_fingerprint = deterministic_interpretation_input_fingerprint(comparison)
        request_fingerprint = requested_interpretation_fingerprint(settings)
        recoverable = (
            candidate is not None
            and candidate.status
            in {
                InterpretationStatus.PENDING.value,
                InterpretationStatus.FAILED.value,
            }
            and candidate.deterministic_input_fingerprint == deterministic_fingerprint
            and candidate.configuration.get("request_fingerprint") == request_fingerprint
        )

        if candidate is not None and not recoverable:
            session.delete(candidate)
            session.flush()
            candidate = None

        if not recoverable:
            interpretation, created, reused_current = ensure_interpretation_candidate(
                session, comparison_id, settings
            )
            if reused_current:
                return InterpretationRequestResult(
                    interpretation_id=interpretation.id,
                    status=interpretation.status,
                    created=False,
                    enqueued=False,
                    reused_current=True,
                )
            candidate = interpretation
        else:
            created = False

        assert candidate is not None
        candidate.status = InterpretationStatus.PENDING.value
        candidate.processing_phase = None
        candidate.celery_task_id = None
        candidate.processing_attempt_id = None
        candidate.error_message = None
        candidate.completed_at = None
        interpretation_id = candidate.id

    return _publish_interpretation(
        interpretation_id,
        session_factory,
        settings,
        created=created,
    )


def _publish_interpretation(
    interpretation_id: uuid.UUID,
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    created: bool,
) -> InterpretationRequestResult:
    try:
        from corpusdelta.worker.celery_app import celery_app

        task = celery_app.send_task(
            "corpusdelta.interpret_comparison",
            args=[str(interpretation_id)],
            queue=settings.celery_analysis_queue,
        )
    except (CeleryError, KombuError, OSError):
        with session_factory.begin() as session:
            candidate = InterpretationRepository(session).get(interpretation_id, for_update=True)
            if candidate is not None and candidate.status == InterpretationStatus.PENDING.value:
                candidate.status = InterpretationStatus.FAILED.value
                candidate.error_message = "Analysis task could not be enqueued"
                candidate.completed_at = datetime.now(UTC)
        return InterpretationRequestResult(
            interpretation_id=interpretation_id,
            status=InterpretationStatus.FAILED.value,
            created=created,
            enqueued=False,
            reused_current=False,
        )

    status = InterpretationStatus.PENDING.value
    with session_factory.begin() as session:
        candidate = InterpretationRepository(session).get(interpretation_id, for_update=True)
        if candidate is not None:
            candidate.celery_task_id = task.id
            status = candidate.status

    return InterpretationRequestResult(
        interpretation_id=interpretation_id,
        status=status,
        created=created,
        enqueued=True,
        reused_current=False,
    )
