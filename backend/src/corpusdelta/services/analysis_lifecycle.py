import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import Comparison, ComparisonItem, ComparisonStatus
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.models.interpretation import (
    InterpretationPacket,
    InterpretationPhase,
    InterpretationStatus,
)
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.repositories.interpretations import InterpretationRepository
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    Level1PacketInterpretation,
    PacketBuildResult,
)
from corpusdelta.services.analysis_llm import OllamaAnalysisClient
from corpusdelta.services.analysis_packets import AnalysisPacketBuilder
from corpusdelta.services.interpretation_identity import (
    deterministic_interpretation_input_fingerprint,
    requested_interpretation_fingerprint,
    resolved_interpretation_fingerprint,
)
from corpusdelta.services.interpretation_validation import (
    InterpretationOutputValidator,
    InterpretationValidationError,
)
from corpusdelta.services.level1_interpretation import (
    Level1InterpretationResult,
    Level1PacketInterpreter,
)
from corpusdelta.services.level2_synthesis import Level2ComparisonSynthesizer, Level2SynthesisResult
from corpusdelta.services.ollama_models import ResolvedModel
from corpusdelta.services.synthesis_inputs import (
    Level1SynthesisSource,
    Level2SynthesisInputBuilder,
)


class InterpretationAnalysisError(RuntimeError):
    pass


def interpretation_advisory_key(comparison_id: uuid.UUID) -> int:
    return (comparison_id.int ^ 0x414E414C59534953) & ((1 << 63) - 1)


class InterpretationAnalysisService:
    """Checkpointed Level 1 + Level 2 lifecycle for one interpretation candidate."""

    def __init__(
        self,
        engine: Engine,
        session_factory: sessionmaker[Session],
        settings: Settings,
        *,
        client_factory: Callable[[Settings], OllamaAnalysisClient] | None = None,
    ) -> None:
        self.engine = engine
        self.session_factory = session_factory
        self.settings = settings
        self.client_factory = client_factory or OllamaAnalysisClient
        self.validator = InterpretationOutputValidator(settings)

    def process(self, interpretation_id: uuid.UUID) -> None:
        comparison_id = self._comparison_id(interpretation_id)
        if comparison_id is None:
            return
        key = interpretation_advisory_key(comparison_id)
        with self.engine.connect() as connection:
            if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}):
                return
            try:
                self._process_locked(interpretation_id)
            finally:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})

    def _comparison_id(self, interpretation_id: uuid.UUID) -> uuid.UUID | None:
        with self.session_factory() as session:
            interpretation = InterpretationRepository(session).get(interpretation_id)
            return interpretation.comparison_id if interpretation is not None else None

    def _process_locked(self, interpretation_id: uuid.UUID) -> None:
        started = time.monotonic()
        comparison, source, target, items = self._start_and_load(interpretation_id)
        if comparison is None or source is None or target is None:
            return

        with self.client_factory(self.settings) as client:
            model = client.resolve_model()
            self._bind_resolved_model(interpretation_id, model)
            packet_build = AnalysisPacketBuilder(self.settings).build(items)
            if not packet_build.packets:
                raise InterpretationAnalysisError(
                    "Comparison has no eligible changed findings for AI interpretation"
                )
            self._sync_packets(interpretation_id, packet_build)

            interpreter = Level1PacketInterpreter(self.settings, client, validator=self.validator)
            sources: list[Level1SynthesisSource] = []
            level1_results: list[Level1InterpretationResult] = []
            for packet in packet_build.packets:
                output, result = self._level1_output(
                    interpretation_id,
                    packet,
                    interpreter,
                    model=model,
                    source_year=source.year,
                    target_year=target.year,
                )
                sources.append(Level1SynthesisSource(packet=packet, interpretation=output))
                if result is not None:
                    level1_results.append(result)

            self._set_phase(interpretation_id, InterpretationPhase.SYNTHESIS.value)
            context = Level2SynthesisInputBuilder(self.settings, validator=self.validator).build(
                sources,
                source_year=source.year,
                target_year=target.year,
                deterministic_summary=dict(comparison.summary or {}),
                packet_build_coverage=packet_build.coverage,
            )
            synthesis_result = Level2ComparisonSynthesizer(
                self.settings, client, validator=self.validator
            ).synthesize(context, model=model)

        self._promote_ready(
            interpretation_id,
            packet_build=packet_build,
            level1_results=level1_results,
            synthesis_result=synthesis_result,
            duration_seconds=time.monotonic() - started,
        )

    def _start_and_load(
        self, interpretation_id: uuid.UUID
    ) -> tuple[
        Comparison | None,
        Document | None,
        Document | None,
        list[ComparisonItem],
    ]:
        with self.session_factory.begin() as session:
            repository = InterpretationRepository(session)
            interpretation = repository.get(interpretation_id, for_update=True)
            if interpretation is None or interpretation.status in {
                InterpretationStatus.READY.value,
                InterpretationStatus.FAILED.value,
            }:
                return None, None, None, []
            comparison = ComparisonRepository(session).get(
                interpretation.comparison_id, for_update=True
            )
            if comparison is None or comparison.status != ComparisonStatus.READY.value:
                raise InterpretationAnalysisError(
                    "AI interpretation requires its deterministic comparison to remain READY"
                )
            expected_fingerprint = deterministic_interpretation_input_fingerprint(comparison)
            if interpretation.deterministic_input_fingerprint != expected_fingerprint:
                raise InterpretationAnalysisError(
                    "Deterministic comparison input changed after interpretation was requested"
                )
            requested_fingerprint = requested_interpretation_fingerprint(self.settings)
            if interpretation.configuration.get("request_fingerprint") != requested_fingerprint:
                raise InterpretationAnalysisError(
                    "Analysis configuration changed after interpretation was requested"
                )
            interpretation.status = InterpretationStatus.PROCESSING.value
            interpretation.processing_phase = InterpretationPhase.PACKET_ANALYSIS.value
            interpretation.processing_attempt_id = uuid.uuid4()
            interpretation.started_at = interpretation.started_at or datetime.now(UTC)
            interpretation.completed_at = None
            interpretation.error_message = None

        with self.session_factory() as session:
            interpretation = InterpretationRepository(session).get(interpretation_id)
            if interpretation is None:
                return None, None, None, []
            comparison = ComparisonRepository(session).get(interpretation.comparison_id)
            if comparison is None:
                return None, None, None, []
            source = session.get(Document, comparison.source_document_id)
            target = session.get(Document, comparison.target_document_id)
            if source is None or target is None:
                raise InterpretationAnalysisError("Comparison documents are unavailable")
            if (
                source.status != DocumentStatus.READY.value
                or target.status != DocumentStatus.READY.value
            ):
                raise InterpretationAnalysisError("Comparison documents are no longer ready")
            if source.year >= target.year:
                raise InterpretationAnalysisError(
                    "AI interpretation requires canonical older-to-newer temporal direction"
                )
            items = InterpretationRepository(session).comparison_items(comparison.id)
            return comparison, source, target, items

    def _bind_resolved_model(self, interpretation_id: uuid.UUID, model: ResolvedModel) -> None:
        final_fingerprint = resolved_interpretation_fingerprint(self.settings, model)
        with self.session_factory.begin() as session:
            interpretation = InterpretationRepository(session).get(
                interpretation_id, for_update=True
            )
            if interpretation is None or interpretation.status == InterpretationStatus.FAILED.value:
                return
            model_changed = interpretation.model_digest is not None and (
                interpretation.model_digest != model.digest
                or interpretation.canonical_model != model.canonical_name
            )
            if model_changed:
                session.execute(
                    delete(InterpretationPacket).where(
                        InterpretationPacket.interpretation_id == interpretation_id
                    )
                )
                interpretation.synthesis = {}
                interpretation.metrics = {}
            interpretation.canonical_model = model.canonical_name
            interpretation.model_digest = model.digest
            interpretation.interpretation_config_fingerprint = final_fingerprint
            configuration = dict(interpretation.configuration or {})
            configuration.update(
                {
                    "canonical_model": model.canonical_name,
                    "model_digest": model.digest,
                    "resolved_fingerprint": final_fingerprint,
                }
            )
            interpretation.configuration = configuration

    def _sync_packets(self, interpretation_id: uuid.UUID, packet_build: PacketBuildResult) -> None:
        packet_by_key = {packet.packet_key: packet for packet in packet_build.packets}
        with self.session_factory.begin() as session:
            rows = list(
                session.scalars(
                    select(InterpretationPacket)
                    .where(InterpretationPacket.interpretation_id == interpretation_id)
                    .with_for_update()
                )
            )
            existing = {row.packet_key: row for row in rows}
            for existing_row in rows:
                if existing_row.packet_key not in packet_by_key:
                    session.delete(existing_row)

            for packet in packet_build.packets:
                row = existing.get(packet.packet_key)
                if row is None:
                    row = InterpretationPacket(
                        interpretation_id=interpretation_id,
                        packet_key=packet.packet_key,
                        packet_type=packet.packet_type,
                        status=InterpretationStatus.PENDING.value,
                        primary_comparison_item_id=packet.primary_comparison_item_id,
                        included_comparison_item_ids=[
                            str(item) for item in packet.included_comparison_item_ids
                        ],
                        allowed_evidence_ids=[str(item) for item in packet.allowed_evidence_ids],
                        packet_input_fingerprint=packet.packet_input_fingerprint,
                        sequence=packet.sequence,
                        priority=packet.priority,
                        result={},
                        metrics={},
                    )
                    session.add(row)
                    continue

                if row.packet_input_fingerprint != packet.packet_input_fingerprint:
                    row.status = InterpretationStatus.PENDING.value
                    row.result = {}
                    row.metrics = {}
                    row.error_message = None
                    row.started_at = None
                    row.completed_at = None
                row.packet_type = packet.packet_type
                row.primary_comparison_item_id = packet.primary_comparison_item_id
                row.included_comparison_item_ids = [
                    str(item) for item in packet.included_comparison_item_ids
                ]
                row.allowed_evidence_ids = [str(item) for item in packet.allowed_evidence_ids]
                row.packet_input_fingerprint = packet.packet_input_fingerprint
                row.sequence = packet.sequence
                row.priority = packet.priority

    def _level1_output(
        self,
        interpretation_id: uuid.UUID,
        packet: AnalysisPacket,
        interpreter: Level1PacketInterpreter,
        *,
        model: ResolvedModel,
        source_year: int,
        target_year: int,
    ) -> tuple[Level1PacketInterpretation, Level1InterpretationResult | None]:
        cached = self._validated_cached_packet(
            interpretation_id,
            packet,
            source_year=source_year,
            target_year=target_year,
        )
        if cached is not None:
            return cached, None

        self._mark_packet_processing(interpretation_id, packet.packet_key)
        result = interpreter.interpret(
            packet,
            model=model,
            source_year=source_year,
            target_year=target_year,
        )
        with self.session_factory.begin() as session:
            row = self._packet_row(session, interpretation_id, packet.packet_key, for_update=True)
            if row is None:
                raise InterpretationAnalysisError(
                    "Interpretation packet disappeared during analysis"
                )
            row.result = result.output.model_dump(mode="json")
            row.metrics = self._level1_metrics(result)
            row.status = InterpretationStatus.READY.value
            row.error_message = None
            row.completed_at = datetime.now(UTC)
        return result.output, result

    def _validated_cached_packet(
        self,
        interpretation_id: uuid.UUID,
        packet: AnalysisPacket,
        *,
        source_year: int,
        target_year: int,
    ) -> Level1PacketInterpretation | None:
        with self.session_factory.begin() as session:
            row = self._packet_row(session, interpretation_id, packet.packet_key, for_update=True)
            if (
                row is None
                or row.status != InterpretationStatus.READY.value
                or row.packet_input_fingerprint != packet.packet_input_fingerprint
                or not row.result
            ):
                return None
            try:
                output = Level1PacketInterpretation.model_validate(row.result)
                return self.validator.validate_level1(
                    packet,
                    output,
                    allowed_years=(source_year, target_year),
                )
            except (ValueError, InterpretationValidationError):
                row.status = InterpretationStatus.PENDING.value
                row.result = {}
                row.metrics = {}
                row.error_message = None
                row.completed_at = None
                return None

    def _mark_packet_processing(self, interpretation_id: uuid.UUID, packet_key: str) -> None:
        with self.session_factory.begin() as session:
            row = self._packet_row(session, interpretation_id, packet_key, for_update=True)
            if row is None:
                raise InterpretationAnalysisError("Interpretation packet is unavailable")
            row.status = InterpretationStatus.PROCESSING.value
            row.started_at = row.started_at or datetime.now(UTC)
            row.completed_at = None
            row.error_message = None

    def _set_phase(self, interpretation_id: uuid.UUID, phase: str) -> None:
        with self.session_factory.begin() as session:
            interpretation = InterpretationRepository(session).get(
                interpretation_id, for_update=True
            )
            if interpretation is not None:
                interpretation.processing_phase = phase

    def _promote_ready(
        self,
        interpretation_id: uuid.UUID,
        *,
        packet_build: PacketBuildResult,
        level1_results: Sequence[Level1InterpretationResult],
        synthesis_result: Level2SynthesisResult,
        duration_seconds: float,
    ) -> None:
        with self.session_factory.begin() as session:
            repository = InterpretationRepository(session)
            candidate = repository.get(interpretation_id, for_update=True)
            if candidate is None:
                return
            if candidate.status == InterpretationStatus.READY.value and candidate.is_current:
                return
            if candidate.status == InterpretationStatus.FAILED.value:
                return
            current = repository.current_for_comparison(candidate.comparison_id, for_update=True)
            if current is not None and current.id != candidate.id:
                current.is_current = False
                session.flush()

            candidate.status = InterpretationStatus.READY.value
            candidate.processing_phase = None
            candidate.synthesis = synthesis_result.output.model_dump(mode="json")
            candidate.metrics = self._interpretation_metrics(
                packet_build,
                level1_results,
                synthesis_result,
                duration_seconds=duration_seconds,
            )
            candidate.error_message = None
            candidate.completed_at = datetime.now(UTC)
            candidate.supersedes_interpretation_id = None
            candidate.is_current = True
            session.flush()

            if current is not None and current.id != candidate.id:
                session.delete(current)

    @staticmethod
    def _packet_row(
        session: Session,
        interpretation_id: uuid.UUID,
        packet_key: str,
        *,
        for_update: bool,
    ) -> InterpretationPacket | None:
        statement = select(InterpretationPacket).where(
            InterpretationPacket.interpretation_id == interpretation_id,
            InterpretationPacket.packet_key == packet_key,
        )
        if for_update:
            statement = statement.with_for_update()
        return session.scalar(statement)

    @staticmethod
    def _level1_metrics(result: Level1InterpretationResult) -> dict[str, Any]:
        return {
            "call_count": result.call_count,
            "repair_count": result.repair_count,
            "generation": [asdict(metric) for metric in result.generation_metrics],
        }

    @staticmethod
    def _interpretation_metrics(
        packet_build: PacketBuildResult,
        level1_results: Sequence[Level1InterpretationResult],
        synthesis_result: Level2SynthesisResult,
        *,
        duration_seconds: float,
    ) -> dict[str, Any]:
        return {
            "duration_seconds": round(duration_seconds, 4),
            "packet_count": len(packet_build.packets),
            "packet_build_coverage": packet_build.coverage.model_dump(mode="json"),
            "level1_generated_packet_count": len(level1_results),
            "level1_call_count": sum(result.call_count for result in level1_results),
            "level1_repair_count": sum(result.repair_count for result in level1_results),
            "synthesis_call_count": synthesis_result.call_count,
            "synthesis_repair_count": synthesis_result.repair_count,
            "synthesis_generation": [
                asdict(metric) for metric in synthesis_result.generation_metrics
            ],
        }
