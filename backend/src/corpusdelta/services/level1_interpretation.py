from dataclasses import dataclass

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import AnalysisPacket, Level1PacketInterpretation
from corpusdelta.services.analysis_llm import (
    AnalysisGenerationMetrics,
    AnalysisOutputTruncatedError,
    AnalysisStructuredOutputError,
    OllamaAnalysisClient,
)
from corpusdelta.services.interpretation_normalization import normalize_level1_traceability
from corpusdelta.services.interpretation_output_schema import level1_output_schema
from corpusdelta.services.interpretation_prompts import Level1PromptRenderer
from corpusdelta.services.interpretation_validation import (
    InterpretationOutputValidator,
    InterpretationValidationError,
)
from corpusdelta.services.ollama_models import ResolvedModel


class Level1InterpretationRejectedError(RuntimeError):
    """Model output remained analytically invalid after the bounded repair policy."""

    def __init__(self, issues: tuple[str, ...]) -> None:
        self.issues = issues or ("Level 1 interpretation failed validation",)
        super().__init__("; ".join(self.issues))


@dataclass(frozen=True)
class Level1InterpretationResult:
    output: Level1PacketInterpretation
    model: ResolvedModel
    call_count: int
    repair_count: int
    generation_metrics: tuple[AnalysisGenerationMetrics, ...]


class Level1PacketInterpreter:
    """Generate and validate one bounded Level 1 packet interpretation."""

    def __init__(
        self,
        settings: Settings,
        client: OllamaAnalysisClient,
        *,
        prompt_renderer: Level1PromptRenderer | None = None,
        validator: InterpretationOutputValidator | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.prompt_renderer = prompt_renderer or Level1PromptRenderer(settings)
        self.validator = validator or InterpretationOutputValidator(settings)

    def interpret(
        self,
        packet: AnalysisPacket,
        *,
        model: ResolvedModel,
        source_year: int,
        target_year: int,
    ) -> Level1InterpretationResult:
        bundle = self.prompt_renderer.render(
            packet,
            source_year=source_year,
            target_year=target_year,
        )
        messages = list(bundle.messages)
        metrics: list[AnalysisGenerationMetrics] = []
        call_count = 0
        last_issues: tuple[str, ...] = ()
        max_calls = self.settings.analysis_repair_attempts + 1

        for attempt in range(max_calls):
            call_count += 1
            try:
                generated = self.client.chat_structured(
                    messages,
                    model=model,
                    output_type=Level1PacketInterpretation,
                    max_output_tokens=(
                        self.settings.analysis_packet_max_output_tokens * (4 if attempt else 1)
                    ),
                    output_schema=level1_output_schema(self.settings, packet),
                    think_level="low" if attempt else None,
                )
            except AnalysisOutputTruncatedError:
                last_issues = (
                    "Previous response exceeded the configured structured-output token limit; "
                    "return a more concise result",
                )
                if attempt + 1 >= max_calls:
                    raise Level1InterpretationRejectedError(last_issues) from None
                messages.append(self.prompt_renderer.repair_message(last_issues))
                continue
            except AnalysisStructuredOutputError:
                last_issues = (
                    "Previous response did not satisfy the required structured-output schema",
                )
                if attempt + 1 >= max_calls:
                    raise Level1InterpretationRejectedError(last_issues) from None
                messages.append(self.prompt_renderer.repair_message(last_issues))
                continue

            metrics.append(generated.metrics)
            normalized_output = normalize_level1_traceability(
                generated.output.model_copy(
                    update={
                        "schema_version": self.settings.analysis_schema_version,
                        "packet_key": packet.packet_key,
                    }
                ),
                evidence_by_id={evidence.id: evidence for evidence in packet.evidence},
                numeric_facts_by_id={
                    numeric_fact.numeric_fact_id: numeric_fact
                    for numeric_fact in packet.numeric_facts
                },
            )
            try:
                validated = self.validator.validate_level1(
                    packet,
                    normalized_output,
                    allowed_years=(source_year, target_year),
                )
            except InterpretationValidationError as error:
                last_issues = error.issues
                if attempt + 1 >= max_calls:
                    raise Level1InterpretationRejectedError(last_issues) from error
                messages.append(self.prompt_renderer.repair_message(last_issues))
                continue

            return Level1InterpretationResult(
                output=validated,
                model=generated.model,
                call_count=call_count,
                repair_count=call_count - 1,
                generation_metrics=tuple(metrics),
            )

        raise Level1InterpretationRejectedError(last_issues)
