import uuid
from typing import Annotated, cast

from fastapi import APIRouter, HTTPException, Query, Response, status

from corpusdelta.api.dependencies import DatabaseSession
from corpusdelta.api.routes.comparisons import require_comparison
from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal
from corpusdelta.models.comparison import Comparison, ComparisonStatus
from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationStatus
from corpusdelta.repositories.interpretations import InterpretationRepository
from corpusdelta.schemas.interpretation_api import (
    InterpretationLifecycleStatus,
    InterpretationPacketList,
    InterpretationResultResponse,
    InterpretationStatusResponse,
    InterpretationTriggerResponse,
)
from corpusdelta.services.analysis_jobs import (
    InterpretationRequestError,
    InterpretationRequestResult,
    request_interpretation,
    retry_interpretation,
)
from corpusdelta.services.interpretation_api import (
    InterpretationPresentationError,
    evaluate_currentness,
    generation_status,
    grounded_observation_responses,
    packet_response,
    provenance,
    validated_synthesis,
)

router = APIRouter(
    prefix="/comparisons/{comparison_id}/interpretation",
    tags=["interpretations"],
)


def _require_ready_comparison(comparison_id: uuid.UUID, session: DatabaseSession) -> Comparison:
    comparison = require_comparison(session, comparison_id)
    if comparison.status != ComparisonStatus.READY.value:
        raise HTTPException(
            status_code=409,
            detail="AI interpretation requires a READY comparison",
        )
    return comparison


def _current_and_candidate(
    session: DatabaseSession, comparison_id: uuid.UUID
) -> tuple[ComparisonInterpretation | None, ComparisonInterpretation | None]:
    repository = InterpretationRepository(session)
    current = repository.current_for_comparison(comparison_id)
    candidate = repository.latest_candidate_for_comparison(
        comparison_id,
        current_id=current.id if current is not None else None,
    )
    return current, candidate


def _trigger_response(result: InterpretationRequestResult) -> InterpretationTriggerResponse:
    return InterpretationTriggerResponse(
        interpretation_id=result.interpretation_id,
        status=cast(InterpretationLifecycleStatus, result.status),
        created=result.created,
        enqueued=result.enqueued,
        reused_current=result.reused_current,
    )


def _raise_if_publication_failed(result: InterpretationTriggerResponse) -> None:
    if result.status == InterpretationStatus.FAILED.value and not result.enqueued:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "AI interpretation is recoverable but could not be enqueued",
                "interpretation_id": str(result.interpretation_id),
            },
        )


@router.post("", response_model=InterpretationTriggerResponse)
def create_interpretation(
    comparison_id: uuid.UUID,
    session: DatabaseSession,
    response: Response,
    force: Annotated[bool, Query()] = False,
) -> InterpretationTriggerResponse:
    comparison = _require_ready_comparison(comparison_id, session)
    settings = get_settings()
    current, candidate = _current_and_candidate(session, comparison_id)
    currentness = evaluate_currentness(comparison, current, candidate, settings)
    effective_force = force or currentness == "STALE"
    try:
        request_result = request_interpretation(
            comparison_id,
            SessionLocal,
            settings,
            force=effective_force,
        )
    except InterpretationRequestError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    result = _trigger_response(request_result)
    _raise_if_publication_failed(result)
    response.status_code = status.HTTP_200_OK if result.reused_current else status.HTTP_202_ACCEPTED
    return result


@router.get("/status", response_model=InterpretationStatusResponse)
def get_interpretation_status(
    comparison_id: uuid.UUID, session: DatabaseSession
) -> InterpretationStatusResponse:
    comparison = require_comparison(session, comparison_id)
    repository = InterpretationRepository(session)
    current, candidate = _current_and_candidate(session, comparison_id)
    currentness = evaluate_currentness(comparison, current, candidate, get_settings())
    return InterpretationStatusResponse(
        comparison_id=comparison.id,
        comparison_status=cast(InterpretationLifecycleStatus, comparison.status),
        currentness=currentness,
        current=(
            generation_status(current, repository.packets(current.id))
            if current is not None
            else None
        ),
        candidate=(
            generation_status(candidate, repository.packets(candidate.id))
            if candidate is not None
            else None
        ),
    )


@router.get("", response_model=InterpretationResultResponse)
def get_interpretation(
    comparison_id: uuid.UUID, session: DatabaseSession
) -> InterpretationResultResponse:
    comparison = require_comparison(session, comparison_id)
    repository = InterpretationRepository(session)
    current, candidate = _current_and_candidate(session, comparison_id)
    if current is None or current.status != InterpretationStatus.READY.value:
        raise HTTPException(status_code=404, detail="No successful AI interpretation is available")

    currentness = evaluate_currentness(comparison, current, candidate, get_settings())
    if currentness is None:
        currentness = "UNKNOWN"
    if current.completed_at is None:
        raise HTTPException(status_code=500, detail="Stored AI interpretation is incomplete")

    try:
        synthesis = validated_synthesis(current)
    except InterpretationPresentationError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    packets = repository.packets(current.id)
    try:
        grounded_observations = grounded_observation_responses(current, synthesis, packets)
    except InterpretationPresentationError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    return InterpretationResultResponse(
        comparison_id=comparison.id,
        interpretation_id=current.id,
        currentness=currentness,
        synthesis=synthesis,
        grounded_observations=grounded_observations,
        provenance=provenance(current),
        metrics=dict(current.metrics or {}),
        packet_count=len(packets),
        completed_at=current.completed_at,
    )


@router.get("/packets", response_model=InterpretationPacketList)
def get_interpretation_packets(
    comparison_id: uuid.UUID,
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> InterpretationPacketList:
    require_comparison(session, comparison_id)
    repository = InterpretationRepository(session)
    current = repository.current_for_comparison(comparison_id)
    if current is None or current.status != InterpretationStatus.READY.value:
        raise HTTPException(status_code=404, detail="No successful AI interpretation is available")

    rows = repository.packets(current.id)
    selected = rows[offset : offset + limit]
    try:
        items = [packet_response(session, comparison_id, packet) for packet in selected]
    except (InterpretationPresentationError, ValueError) as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    return InterpretationPacketList(
        items=items,
        total=len(rows),
        offset=offset,
        limit=limit,
    )


@router.post("/process", response_model=InterpretationTriggerResponse)
def process_interpretation(
    comparison_id: uuid.UUID,
    session: DatabaseSession,
    response: Response,
) -> InterpretationTriggerResponse:
    _require_ready_comparison(comparison_id, session)
    try:
        request_result = retry_interpretation(comparison_id, SessionLocal, get_settings())
    except InterpretationRequestError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    result = _trigger_response(request_result)
    _raise_if_publication_failed(result)
    response.status_code = status.HTTP_200_OK if result.reused_current else status.HTTP_202_ACCEPTED
    return result
