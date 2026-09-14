from dataclasses import dataclass

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import (
    Level2ComparisonSynthesis,
    Level2GroupedThemes,
    Level2SynthesisInput,
)
from corpusdelta.services.analysis_llm import (
    AnalysisGenerationMetrics,
    AnalysisOutputTruncatedError,
    AnalysisStructuredOutputError,
    OllamaAnalysisClient,
)
from corpusdelta.services.interpretation_output_schema import level2_output_schema
from corpusdelta.services.interpretation_prompts import Level2PromptRenderer
from corpusdelta.services.interpretation_validation import (
    InterpretationOutputValidator,
    InterpretationValidationError,
)
from corpusdelta.services.ollama_models import ResolvedModel
from corpusdelta.services.synthesis_inputs import Level2SynthesisContext


class Level2SynthesisRejectedError(RuntimeError):
    """Comparison synthesis remained invalid after the bounded repair policy."""

    def __init__(self, issues: tuple[str, ...]) -> None:
        self.issues = issues or ("Level 2 synthesis failed validation",)
        super().__init__("; ".join(self.issues))


@dataclass(frozen=True)
class Level2SynthesisResult:
    output: Level2ComparisonSynthesis
    model: ResolvedModel
    call_count: int
    repair_count: int
    generation_metrics: tuple[AnalysisGenerationMetrics, ...]


def deterministic_level2_envelope(
    settings: Settings,
    synthesis_input: Level2SynthesisInput,
    grouping: Level2GroupedThemes,
) -> Level2ComparisonSynthesis:
    """Wrap model grouping output in the deterministic schema-v2 envelope.

    Only ``major_themes`` comes from the model. Coverage is copied from the authoritative
    synthesis input; claims and contradictions are empty because Level 2 inherits Level 1
    authority through observation IDs instead of re-emitting facts; headline and
    overall_assessment are null because no deterministic code should fabricate assessment
    prose and the model is not asked for it.
    """

    return Level2ComparisonSynthesis(
        schema_version=settings.analysis_schema_version,
        headline=None,
        overall_assessment=None,
        major_themes=list(grouping.major_themes),
        claims=[],
        contradictions=[],
        uncertainties=[],
        coverage=synthesis_input.coverage,
        limitations=[],
    )


class Level2ComparisonSynthesizer:
    """Generate and validate one grounded comparison-level synthesis."""

    def __init__(
        self,
        settings: Settings,
        client: OllamaAnalysisClient,
        *,
        prompt_renderer: Level2PromptRenderer | None = None,
        validator: InterpretationOutputValidator | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.prompt_renderer = prompt_renderer or Level2PromptRenderer(settings)
        self.validator = validator or InterpretationOutputValidator(settings)

    def synthesize(
        self,
        context: Level2SynthesisContext,
        *,
        model: ResolvedModel,
    ) -> Level2SynthesisResult:
        synthesis_input = context.synthesis_input
        bundle = self.prompt_renderer.render(synthesis_input)
        system_message = bundle.messages[0]
        messages = list(bundle.messages)
        output_schema = level2_output_schema(self.settings, synthesis_input)
        metrics: list[AnalysisGenerationMetrics] = []
        call_count = 0
        last_issues: tuple[str, ...] = ()
        max_calls = self.settings.analysis_repair_attempts + 1

        for attempt in range(max_calls):
            call_count = attempt + 1
            try:
                generated = self.client.chat_structured(
                    messages,
                    model=model,
                    output_type=Level2GroupedThemes,
                    max_output_tokens=(
                        self.settings.analysis_synthesis_max_output_tokens * (4 if attempt else 1)
                    ),
                    output_schema=output_schema,
                    think_level="low" if attempt else None,
                )
            except AnalysisOutputTruncatedError:
                last_issues = (
                    "Previous grouping exceeded the configured structured-output token limit; "
                    "return a more concise grouping",
                )
            except AnalysisStructuredOutputError:
                last_issues = (
                    "Previous grouping did not satisfy the required structured-output schema",
                )
            else:
                metrics.append(generated.metrics)
                envelope = deterministic_level2_envelope(
                    self.settings, synthesis_input, generated.output
                )
                try:
                    validated = self.validator.validate_level2(
                        synthesis_input,
                        envelope,
                        evidence_by_id=context.evidence_by_id,
                        numeric_facts_by_id=context.numeric_facts_by_id,
                    )
                except InterpretationValidationError as error:
                    last_issues = error.issues
                else:
                    return Level2SynthesisResult(
                        output=validated,
                        model=generated.model,
                        call_count=call_count,
                        repair_count=call_count - 1,
                        generation_metrics=tuple(metrics),
                    )

            if attempt + 1 >= max_calls:
                break
            # Repair restarts from the system contract plus a compact repair request that
            # re-supplies the catalog. The invalid attempt is never echoed back.
            messages = [
                system_message,
                self.prompt_renderer.repair_message(
                    last_issues,
                    synthesis_input=synthesis_input,
                ),
            ]

        raise Level2SynthesisRejectedError(last_issues)
