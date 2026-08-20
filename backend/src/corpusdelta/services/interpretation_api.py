import uuid
from collections.abc import Callable, Sequence
from typing import cast

from sqlalchemy.orm import Session

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import Comparison
from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationPacket
from corpusdelta.repositories.interpretations import InterpretationRepository
from corpusdelta.schemas.interpretation import (
    InterpretationClaim,
    InterpretationContradiction,
    Level1PacketInterpretation,
    Level2ComparisonSynthesis,
)
from corpusdelta.schemas.interpretation_api import (
    InterpretationCurrentness,
    InterpretationEvidenceResponse,
    InterpretationGenerationStatusResponse,
    InterpretationLifecycleStatus,
    InterpretationPacketProgress,
    InterpretationPacketResponse,
    InterpretationPacketType,
    InterpretationProcessingPhase,
    InterpretationProvenanceResponse,
)
from corpusdelta.services.analysis_llm import AnalysisLLMError, OllamaAnalysisClient
from corpusdelta.services.interpretation_identity import (
    deterministic_interpretation_input_fingerprint,
    requested_interpretation_fingerprint,
)


class InterpretationPresentationError(RuntimeError):
    pass


def evaluate_currentness(
    comparison: Comparison,
    current: ComparisonInterpretation | None,
    candidate: ComparisonInterpretation | None,
    settings: Settings,
    *,
    client_factory: Callable[[Settings], OllamaAnalysisClient] | None = None,
) -> InterpretationCurrentness | None:
    if current is None:
        return None

    if candidate is not None and candidate.supersedes_interpretation_id == current.id:
        return "STALE"

    if current.deterministic_input_fingerprint != deterministic_interpretation_input_fingerprint(
        comparison
    ):
        return "STALE"
    if current.configuration.get("request_fingerprint") != requested_interpretation_fingerprint(
        settings
    ):
        return "STALE"
    if current.canonical_model is None or current.model_digest is None:
        return "UNKNOWN"

    probe_settings = settings.model_copy(
        update={
            "analysis_read_timeout_seconds": min(settings.analysis_read_timeout_seconds, 5),
            "analysis_http_max_retries": 0,
        }
    )
    factory = client_factory or OllamaAnalysisClient
    try:
        with factory(probe_settings) as client:
            model = client.resolve_model()
    except AnalysisLLMError:
        return "UNKNOWN"

    if model.canonical_name != current.canonical_model or model.digest != current.model_digest:
        return "STALE"
    return "CURRENT"


def generation_status(
    interpretation: ComparisonInterpretation,
    packets: Sequence[InterpretationPacket],
) -> InterpretationGenerationStatusResponse:
    counts = {"PENDING": 0, "PROCESSING": 0, "READY": 0, "FAILED": 0}
    for packet in packets:
        if packet.status in counts:
            counts[packet.status] += 1

    return InterpretationGenerationStatusResponse(
        id=interpretation.id,
        status=cast(InterpretationLifecycleStatus, interpretation.status),
        processing_phase=cast(
            InterpretationProcessingPhase | None, interpretation.processing_phase
        ),
        is_current=interpretation.is_current,
        supersedes_interpretation_id=interpretation.supersedes_interpretation_id,
        celery_task_id=interpretation.celery_task_id,
        packet_progress=InterpretationPacketProgress(
            total=len(packets),
            pending=counts["PENDING"],
            processing=counts["PROCESSING"],
            ready=counts["READY"],
            failed=counts["FAILED"],
        ),
        provenance=provenance(interpretation),
        metrics=dict(interpretation.metrics or {}),
        error_message=interpretation.error_message,
        started_at=interpretation.started_at,
        completed_at=interpretation.completed_at,
        created_at=interpretation.created_at,
        updated_at=interpretation.updated_at,
    )


def provenance(interpretation: ComparisonInterpretation) -> InterpretationProvenanceResponse:
    return InterpretationProvenanceResponse(
        requested_model=interpretation.requested_model,
        canonical_model=interpretation.canonical_model,
        model_digest=interpretation.model_digest,
        deterministic_input_fingerprint=interpretation.deterministic_input_fingerprint,
        interpretation_config_fingerprint=interpretation.interpretation_config_fingerprint,
        prompt_contract_version=interpretation.prompt_contract_version,
        output_schema_version=interpretation.output_schema_version,
        packet_format_version=interpretation.packet_format_version,
        selection_version=interpretation.selection_version,
        temperature=interpretation.temperature,
        thinking_level=interpretation.thinking_level,
    )


def validated_synthesis(interpretation: ComparisonInterpretation) -> Level2ComparisonSynthesis:
    if not interpretation.synthesis:
        raise InterpretationPresentationError("Stored interpretation synthesis is unavailable")
    try:
        return Level2ComparisonSynthesis.model_validate(interpretation.synthesis)
    except ValueError as error:
        raise InterpretationPresentationError(
            "Stored interpretation synthesis is invalid"
        ) from error


def packet_response(
    session: Session,
    comparison_id: uuid.UUID,
    packet: InterpretationPacket,
) -> InterpretationPacketResponse:
    if not packet.result:
        raise InterpretationPresentationError("Stored interpretation packet result is unavailable")
    try:
        result = Level1PacketInterpretation.model_validate(packet.result)
    except ValueError as error:
        raise InterpretationPresentationError(
            "Stored interpretation packet result is invalid"
        ) from error

    included_item_ids = {uuid.UUID(item_id) for item_id in packet.included_comparison_item_ids}
    allowed_evidence_ids = {uuid.UUID(item_id) for item_id in packet.allowed_evidence_ids}
    observations: list[InterpretationClaim | InterpretationContradiction] = []
    observations.extend(result.claims)
    observations.extend(result.contradictions)
    for claim in observations:
        if not set(claim.comparison_item_ids).issubset(included_item_ids):
            raise InterpretationPresentationError(
                "Stored interpretation references comparison items outside its packet"
            )
        if not set(claim.evidence_ids).issubset(allowed_evidence_ids):
            raise InterpretationPresentationError(
                "Stored interpretation references evidence outside its packet"
            )

    evidence_ids = _referenced_evidence_ids(result)
    evidence_rows = InterpretationRepository(session).evidence_for_comparison(
        comparison_id, evidence_ids
    )
    by_id = {item.id: item for item in evidence_rows}
    missing = [evidence_id for evidence_id in evidence_ids if evidence_id not in by_id]
    if missing:
        raise InterpretationPresentationError(
            "Stored interpretation references unavailable deterministic evidence"
        )
    for claim in observations:
        claim_item_ids = set(claim.comparison_item_ids)
        for evidence_id in claim.evidence_ids:
            if by_id[evidence_id].comparison_item_id not in claim_item_ids:
                raise InterpretationPresentationError(
                    "Stored interpretation evidence does not belong to its cited comparison item"
                )

    return InterpretationPacketResponse(
        id=packet.id,
        packet_key=packet.packet_key,
        packet_type=cast(InterpretationPacketType, packet.packet_type),
        sequence=packet.sequence,
        priority=packet.priority,
        primary_comparison_item_id=packet.primary_comparison_item_id,
        included_comparison_item_ids=[
            uuid.UUID(item_id) for item_id in packet.included_comparison_item_ids
        ],
        result=result,
        evidence=[
            InterpretationEvidenceResponse.model_validate(by_id[evidence_id])
            for evidence_id in evidence_ids
        ],
        metrics=dict(packet.metrics or {}),
        completed_at=packet.completed_at,
    )


def _referenced_evidence_ids(result: Level1PacketInterpretation) -> list[uuid.UUID]:
    ordered: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    observations: list[InterpretationClaim | InterpretationContradiction] = []
    observations.extend(result.claims)
    observations.extend(result.contradictions)
    for claim in observations:
        for evidence_id in claim.evidence_ids:
            if evidence_id not in seen:
                seen.add(evidence_id)
                ordered.append(evidence_id)
    return ordered
