from dataclasses import dataclass

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import Level2ComparisonSynthesis
from corpusdelta.services.analysis_llm import (
    AnalysisGenerationMetrics,
    AnalysisMessage,
    AnalysisOutputTruncatedError,
    AnalysisStructuredOutputError,
    OllamaAnalysisClient,
)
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


class Level2ComparisonSynthesizer:
    """Generate and validate one comparison-level synthesis."""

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
        bundle = self.prompt_renderer.render(context.synthesis_input)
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
                    output_type=Level2ComparisonSynthesis,
                    max_output_tokens=self.settings.analysis_synthesis_max_output_tokens,
                )
            except AnalysisOutputTruncatedError:
                last_issues = (
                    "Previous synthesis exceeded the configured structured-output token limit; "
                    "return a more concise result",
                )
                if attempt + 1 >= max_calls:
                    raise Level2SynthesisRejectedError(last_issues) from None
                messages.append(self.prompt_renderer.repair_message(last_issues))
                continue
            except AnalysisStructuredOutputError:
                last_issues = (
                    "Previous synthesis did not satisfy the required structured-output schema",
                )
                if attempt + 1 >= max_calls:
                    raise Level2SynthesisRejectedError(last_issues) from None
                messages.append(self.prompt_renderer.repair_message(last_issues))
                continue

            metrics.append(generated.metrics)
            try:
                validated = self.validator.validate_level2(
                    context.synthesis_input,
                    generated.output,
                    evidence_by_id=context.evidence_by_id,
                    numeric_facts_by_id=context.numeric_facts_by_id,
                )
            except InterpretationValidationError as error:
                last_issues = error.issues
                if attempt + 1 >= max_calls:
                    raise Level2SynthesisRejectedError(last_issues) from error
                messages.extend(self._validation_repair_messages(generated.output, last_issues))
                continue

            return Level2SynthesisResult(
                output=validated,
                model=generated.model,
                call_count=call_count,
                repair_count=call_count - 1,
                generation_metrics=tuple(metrics),
            )

        raise Level2SynthesisRejectedError(last_issues)

    def _validation_repair_messages(
        self,
        invalid_output: Level2ComparisonSynthesis,
        issues: tuple[str, ...],
    ) -> tuple[AnalysisMessage, AnalysisMessage]:
        return (
            AnalysisMessage(role="assistant", content=invalid_output.model_dump_json()),
            self.prompt_renderer.repair_message(issues),
        )
