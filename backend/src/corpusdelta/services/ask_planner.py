"""Pure deterministic Ask planner.

Decision order is contractual and first-failure-wins:

    intent -> temporal candidates -> edition resolution -> intent x scope compatibility
    -> authority availability -> constraint resolution -> READY

No LLM, retrieval, or analytical projection participates in planning.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from corpusdelta.schemas.ask import AskScopeMode
from corpusdelta.schemas.ask_plan import (
    AUTHORITY_LABELS,
    INTENT_LABELS,
    TEMPORAL_SCOPE_LABELS,
    AskAuthorityKind,
    AskIntent,
    AskPlan,
    AskPlanReason,
    AskPlanStatus,
    AskTemporalScopeKind,
)
from corpusdelta.services.ask_descriptors import AskPlannerCatalog
from corpusdelta.services.ask_lexicon import (
    CHANGE,
    NUMERIC,
    PAIRWISE_ANALYTICAL,
    TABLE_CUES,
    UNRESOLVED_REFERENCES,
    question_terms,
    question_words,
)
from corpusdelta.services.ask_temporal_analytics import (
    ResolvedNumericSeries,
    ResolvedTemporalPattern,
    ResolvedTemporalRanking,
    explain_numeric_series_resolution,
    has_numeric_series_overlap,
    resolve_pattern_metric,
    resolve_temporal_pattern,
    resolve_temporal_ranking,
)
from corpusdelta.services.ask_temporal_parsing import (
    RelativeEdition,
    TemporalCandidates,
    TemporalForm,
    parse_temporal_candidates,
)

INTENT_AUTHORITY: dict[AskIntent, AskAuthorityKind] = {
    AskIntent.DOCUMENT_LOOKUP: AskAuthorityKind.DOCUMENT_EVIDENCE,
    AskIntent.STRUCTURED_TABLE_LOOKUP: AskAuthorityKind.STRUCTURED_TABLE,
    AskIntent.PAIRWISE_CHANGE: AskAuthorityKind.PAIRWISE_COMPARISON,
    AskIntent.MULTI_EDITION_EVOLUTION: AskAuthorityKind.MULTI_EDITION_EVOLUTION,
    AskIntent.NUMERIC_SERIES: AskAuthorityKind.NUMERIC_SERIES,
    AskIntent.TEMPORAL_PATTERN: AskAuthorityKind.PATTERN_ANALYSIS,
    AskIntent.CHANGE_RANKING: AskAuthorityKind.CHANGE_RANKING,
    AskIntent.AMBIGUOUS: AskAuthorityKind.DOCUMENT_EVIDENCE,
    AskIntent.UNSUPPORTED: AskAuthorityKind.DOCUMENT_EVIDENCE,
}
MULTI_EDITION_INTENTS = {
    AskIntent.MULTI_EDITION_EVOLUTION,
    AskIntent.NUMERIC_SERIES,
    AskIntent.TEMPORAL_PATTERN,
    AskIntent.CHANGE_RANKING,
}
TEMPORAL_INTENTS = MULTI_EDITION_INTENTS | {AskIntent.PAIRWISE_CHANGE}
CLARIFICATION_REASONS = {
    AskPlanReason.AMBIGUOUS_TEMPORAL_SCOPE,
    AskPlanReason.AMBIGUOUS_METRIC,
    AskPlanReason.AMBIGUOUS_ENTITY,
    AskPlanReason.UNRESOLVED_REFERENCE,
}
PAIR_SCOPES = {AskTemporalScopeKind.LATEST_PAIR, AskTemporalScopeKind.EXPLICIT_PAIR}
MINIMUM_MULTI_EDITION_COUNT = 3


@dataclass(frozen=True)
class IntentSignals:
    """Lexical signals parsed from the question before any descriptor is loaded."""

    ranking: ResolvedTemporalRanking
    pattern: ResolvedTemporalPattern
    change: bool
    pairwise_analytical: bool
    numeric_words: bool
    table_cue: bool
    candidates: TemporalCandidates

    @property
    def needs_temporal_catalog(self) -> bool:
        return bool(
            self.ranking.intent is not None
            or self.ranking.invalid
            or self.pattern.pattern is not None
            or self.pattern.invalid
            or self.change
            or self.pairwise_analytical
            or self.candidates.multi
            or self.candidates.relative == RelativeEdition.LATEST_PAIR
            or len(self.candidates.years) >= 2
        )

    @property
    def explicit_pair(self) -> tuple[int, int] | None:
        years = self.candidates.years
        if len(years) == 2:
            return (years[0], years[1])
        return None


@dataclass(frozen=True)
class AskPlanExecution:
    """Internal executor inputs that are not part of the projected plan."""

    resolution: ResolvedNumericSeries | None = None


def detect_intent_signals(question: str) -> IntentSignals:
    words = question_words(question)
    return IntentSignals(
        ranking=resolve_temporal_ranking(question),
        pattern=resolve_temporal_pattern(question),
        change=bool(words & CHANGE),
        pairwise_analytical=bool(words & PAIRWISE_ANALYTICAL),
        numeric_words=bool(words & NUMERIC),
        table_cue=bool(words & TABLE_CUES),
        candidates=parse_temporal_candidates(question),
    )


def select_intent(question: str, signals: IntentSignals, catalog: AskPlannerCatalog) -> AskIntent:
    """Apply the fixed operator precedence; a recognised operator never redirects."""

    if signals.ranking.invalid:
        return AskIntent.UNSUPPORTED
    if signals.ranking.intent is not None:
        return AskIntent.CHANGE_RANKING
    if signals.pattern.invalid:
        return AskIntent.AMBIGUOUS
    if signals.pattern.pattern is not None:
        return AskIntent.TEMPORAL_PATTERN
    if signals.candidates.multi:
        numeric_overlap = bool(catalog.numeric_series) and has_numeric_series_overlap(
            question, catalog.numeric_series
        )
        if numeric_overlap or signals.numeric_words:
            return AskIntent.NUMERIC_SERIES
        return AskIntent.MULTI_EDITION_EVOLUTION
    if signals.change or signals.pairwise_analytical:
        return AskIntent.PAIRWISE_CHANGE
    if signals.table_cue and catalog.structured_table_available:
        return AskIntent.STRUCTURED_TABLE_LOOKUP
    return AskIntent.DOCUMENT_LOOKUP


class AskPlanner:
    def plan(
        self,
        question: str,
        catalog: AskPlannerCatalog,
        *,
        scope_years: list[int],
        signals: IntentSignals | None = None,
    ) -> AskPlan:
        return self.plan_with_execution(
            question, catalog, scope_years=scope_years, signals=signals
        )[0]

    def plan_with_execution(
        self,
        question: str,
        catalog: AskPlannerCatalog,
        *,
        scope_years: list[int],
        signals: IntentSignals | None = None,
    ) -> tuple[AskPlan, AskPlanExecution]:
        signals = signals or detect_intent_signals(question)
        candidates = signals.candidates
        intent = select_intent(question, signals, catalog)
        authority = INTENT_AUTHORITY[intent]
        boundary_years = list(catalog.years)
        requested = list(candidates.years) or sorted(set(scope_years))

        def failed(
            reason: AskPlanReason,
            message: str,
            *,
            scope: AskTemporalScopeKind = AskTemporalScopeKind.UNSPECIFIED,
            resolved: list[int] | None = None,
        ) -> tuple[AskPlan, AskPlanExecution]:
            return self._failed(
                intent, authority, scope, catalog, requested, reason, message, resolved
            ), AskPlanExecution()

        # A. Intent operator conflicts fail closed.
        if intent == AskIntent.UNSUPPORTED:
            return failed(
                AskPlanReason.UNSUPPORTED_INTENT,
                "The requested ranking is unsupported or conflicting. Ask for the largest "
                "increase, the largest decrease, or the largest change of one metric across "
                "all available editions.",
            )
        if intent == AskIntent.AMBIGUOUS:
            return failed(
                AskPlanReason.UNSUPPORTED_INTENT,
                "The question combines conflicting temporal patterns. Ask for one pattern: "
                "consistently increased, consistently decreased, or reversed direction.",
            )

        # B. Temporal candidate conflicts.
        if candidates.conflict:
            return failed(
                AskPlanReason.AMBIGUOUS_TEMPORAL_SCOPE,
                f"The temporal scope is ambiguous ({candidates.conflict_detail}). Name the "
                f"editions explicitly; available editions: {self._years_text(boundary_years)}.",
            )

        # C. Temporal intents need one resolvable family and its temporal plan.
        if intent in TEMPORAL_INTENTS and (
            catalog.family_key is None or not catalog.temporal_available
        ):
            return failed(
                AskPlanReason.FAMILY_NOT_RESOLVED,
                "Temporal analysis requires one document family with a current temporal plan. "
                "Select a single family or its documents and try again.",
            )

        # D. Edition resolution against the hard outer boundary.
        resolved_scope = self._resolve_editions(
            intent, candidates, scope_years, boundary_years, catalog
        )
        if isinstance(resolved_scope, tuple) and isinstance(resolved_scope[0], AskPlanReason):
            reason, message, scope_kind = resolved_scope
            return failed(reason, message, scope=scope_kind)
        scope_kind, resolved = resolved_scope

        # E. Intent x temporal-scope compatibility.
        compatibility = self._compatibility_failure(intent, scope_kind, resolved, catalog)
        if compatibility is not None:
            reason, message = compatibility
            return failed(reason, message, scope=scope_kind, resolved=resolved)

        # F. Authority availability.
        comparison_id = None
        if intent == AskIntent.PAIRWISE_CHANGE:
            comparison_id = catalog.ready_pairs.get((resolved[0], resolved[1]))
            if comparison_id is None:
                return failed(
                    AskPlanReason.AUTHORITY_NOT_AVAILABLE,
                    f"No READY deterministic comparison exists for {resolved[0]} to "
                    f"{resolved[1]}. Create that comparison first; Ask never creates one.",
                    scope=scope_kind,
                    resolved=resolved,
                )
        if intent == AskIntent.MULTI_EDITION_EVOLUTION and not catalog.structural_lineage_available:
            return failed(
                AskPlanReason.AUTHORITY_NOT_AVAILABLE,
                "No deterministic structural lineage is available across the selected editions.",
                scope=scope_kind,
                resolved=resolved,
            )
        if (
            intent
            in {
                AskIntent.NUMERIC_SERIES,
                AskIntent.TEMPORAL_PATTERN,
                AskIntent.CHANGE_RANKING,
            }
            and not catalog.numeric_series
        ):
            return failed(
                AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
                "No comparable deterministic numeric series exists in the selected family and "
                "edition scope. This does not establish that the requested values are absent "
                "from the documents.",
                scope=scope_kind,
                resolved=resolved,
            )

        # G. Intent-specific constraints.
        constraints = self._resolve_constraints(question, intent, signals, catalog)
        if isinstance(constraints, tuple) and isinstance(constraints[0], AskPlanReason):
            reason, message = constraints
            return failed(reason, message, scope=scope_kind, resolved=resolved)
        metrics, entities, resolution = constraints

        plan = AskPlan(
            intent=intent,
            intent_label=INTENT_LABELS[intent],
            authority=authority,
            authority_label=AUTHORITY_LABELS[authority],
            temporal_scope=scope_kind,
            temporal_scope_label=TEMPORAL_SCOPE_LABELS[scope_kind],
            family_key=catalog.family_key,
            requested_editions=requested,
            resolved_editions=resolved,
            document_ids=catalog.document_ids_for(resolved),
            entity_constraints=entities,
            metric_constraints=metrics,
            pattern=str(signals.pattern.pattern) if signals.pattern.pattern else None,
            ranking_intent=str(signals.ranking.intent) if signals.ranking.intent else None,
            comparison_id=comparison_id,
            status=AskPlanStatus.READY,
        )
        return plan, AskPlanExecution(resolution=resolution)

    # -- edition resolution -------------------------------------------------------------

    def _resolve_editions(
        self,
        intent: AskIntent,
        candidates: TemporalCandidates,
        scope_years: list[int],
        boundary_years: list[int],
        catalog: AskPlannerCatalog,
    ) -> tuple[AskTemporalScopeKind, list[int]] | tuple[AskPlanReason, str, AskTemporalScopeKind]:
        explicit = list(candidates.years)
        source = "question"
        if not explicit and candidates.form == TemporalForm.NONE and scope_years:
            explicit = sorted(set(scope_years))
            source = "selection"
        if explicit:
            unavailable = [year for year in explicit if year not in boundary_years]
            if unavailable:
                return (
                    AskPlanReason.EDITION_NOT_AVAILABLE,
                    self._unavailable_message(unavailable, boundary_years, catalog, source),
                    self._explicit_scope_kind(intent, explicit),
                )
            if candidates.form == TemporalForm.RANGE and intent in MULTI_EDITION_INTENTS | {
                AskIntent.DOCUMENT_LOOKUP,
                AskIntent.STRUCTURED_TABLE_LOOKUP,
            }:
                resolved = [year for year in boundary_years if explicit[0] <= year <= explicit[-1]]
            else:
                resolved = explicit
            return self._explicit_scope_kind(intent, resolved), resolved

        if candidates.relative is not None:
            if candidates.relative == RelativeEdition.LATEST:
                if intent == AskIntent.PAIRWISE_CHANGE:
                    return self._latest_pair(boundary_years)
                return AskTemporalScopeKind.SINGLE_EDITION, boundary_years[-1:]
            if candidates.relative == RelativeEdition.PREVIOUS:
                if len(boundary_years) < 2:
                    return (
                        AskPlanReason.EDITION_NOT_AVAILABLE,
                        "No previous edition exists in the selected scope; available editions: "
                        f"{self._years_text(boundary_years)}.",
                        AskTemporalScopeKind.SINGLE_EDITION,
                    )
                if intent == AskIntent.PAIRWISE_CHANGE:
                    return self._latest_pair(boundary_years)
                return AskTemporalScopeKind.SINGLE_EDITION, boundary_years[-2:-1]
            return self._latest_pair(boundary_years)

        if candidates.multi:
            return AskTemporalScopeKind.MULTI_EDITION, list(boundary_years)

        if intent == AskIntent.PAIRWISE_CHANGE:
            return self._latest_pair(boundary_years)
        if intent in MULTI_EDITION_INTENTS:
            return AskTemporalScopeKind.MULTI_EDITION, list(boundary_years)
        return AskTemporalScopeKind.UNSPECIFIED, list(boundary_years)

    @staticmethod
    def _latest_pair(
        boundary_years: list[int],
    ) -> tuple[AskTemporalScopeKind, list[int]] | tuple[AskPlanReason, str, AskTemporalScopeKind]:
        if len(boundary_years) < 2:
            return (
                AskPlanReason.INSUFFICIENT_EDITIONS,
                "A change question compares two editions, but only "
                f"{AskPlanner._years_text(boundary_years)} is available in the selected scope.",
                AskTemporalScopeKind.LATEST_PAIR,
            )
        return AskTemporalScopeKind.LATEST_PAIR, boundary_years[-2:]

    @staticmethod
    def _explicit_scope_kind(intent: AskIntent, years: list[int]) -> AskTemporalScopeKind:
        if len(years) == 1:
            return AskTemporalScopeKind.SINGLE_EDITION
        if len(years) == 2:
            return AskTemporalScopeKind.EXPLICIT_PAIR
        return AskTemporalScopeKind.MULTI_EDITION

    @staticmethod
    def _unavailable_message(
        unavailable: list[int], boundary_years: list[int], catalog: AskPlannerCatalog, source: str
    ) -> str:
        missing = ", ".join(str(year) for year in unavailable)
        available = AskPlanner._years_text(boundary_years)
        if catalog.mode == AskScopeMode.DOCUMENTS:
            return (
                f"Edition {missing} is not among the selected documents ({available}). "
                "Widen the document selection or ask about the selected editions."
            )
        if source == "selection":
            return (
                f"The selected year {missing} has no READY document in this scope; "
                f"available editions: {available}."
            )
        family = f" in family '{catalog.family_key}'" if catalog.family_key else ""
        return f"Edition {missing} is not available{family}; available editions: {available}."

    @staticmethod
    def _years_text(years: list[int]) -> str:
        return ", ".join(str(year) for year in years) if years else "none"

    @staticmethod
    def _candidates_text(values: Sequence[str], limit: int = 8) -> str:
        shown = ", ".join(values[:limit])
        remaining = len(values) - limit
        return f"{shown}, and {remaining} more" if remaining > 0 else shown

    # -- compatibility ------------------------------------------------------------------

    def _compatibility_failure(
        self,
        intent: AskIntent,
        scope_kind: AskTemporalScopeKind,
        resolved: list[int],
        catalog: AskPlannerCatalog,
    ) -> tuple[AskPlanReason, str] | None:
        years = self._years_text(resolved)
        if intent == AskIntent.PAIRWISE_CHANGE:
            if scope_kind == AskTemporalScopeKind.SINGLE_EDITION:
                return (
                    AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE,
                    f"A change question compares two editions, but only {years} was named. "
                    "Name two editions, or ask what that edition says.",
                )
            if scope_kind not in PAIR_SCOPES:
                return (
                    AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE,
                    f"A change question compares exactly two editions; {years} were named. "
                    "Name two editions, or ask how the topic evolved across editions.",
                )
            return None
        if intent in MULTI_EDITION_INTENTS:
            if scope_kind != AskTemporalScopeKind.MULTI_EDITION:
                return (
                    AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE,
                    f"{INTENT_LABELS[intent]} runs across all available editions, not {years}. "
                    "Ask across editions, or ask what changed between two editions.",
                )
            if len(resolved) < MINIMUM_MULTI_EDITION_COUNT:
                return (
                    AskPlanReason.INSUFFICIENT_EDITIONS,
                    f"{INTENT_LABELS[intent]} requires at least three editions; the selected "
                    f"scope has {years}.",
                )
            family_years = list(catalog.family_years)
            if family_years and resolved != family_years:
                return (
                    AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE,
                    f"{INTENT_LABELS[intent]} currently runs across all "
                    f"{len(family_years)} family editions ({self._years_text(family_years)}); "
                    "narrower multi-edition ranges are not supported yet.",
                )
        return None

    # -- constraints --------------------------------------------------------------------

    def _resolve_constraints(
        self,
        question: str,
        intent: AskIntent,
        signals: IntentSignals,
        catalog: AskPlannerCatalog,
    ) -> tuple[list[str], list[str], ResolvedNumericSeries | None] | tuple[AskPlanReason, str]:
        if intent in {AskIntent.CHANGE_RANKING, AskIntent.TEMPORAL_PATTERN}:
            metric = resolve_pattern_metric(question, catalog.numeric_series)
            available = sorted({item.normalized_column for item in catalog.numeric_series})
            if metric.invalid and len(metric.candidates) > 1:
                return (
                    AskPlanReason.AMBIGUOUS_METRIC,
                    "More than one metric matches the question "
                    f"({self._candidates_text(metric.candidates)}); name exactly one metric.",
                )
            if metric.invalid:
                return (
                    AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
                    "The named metric does not match any deterministic numeric series in the "
                    "selected family and edition scope; available metrics: "
                    f"{self._candidates_text(available)}. This does not establish that it is "
                    "absent from "
                    "the documents.",
                )
            if intent == AskIntent.CHANGE_RANKING and metric.metric is None:
                return (
                    AskPlanReason.AMBIGUOUS_METRIC,
                    "Change ranking requires exactly one metric; available metrics: "
                    f"{self._candidates_text(available)}.",
                )
            return ([metric.metric] if metric.metric else [], [], None)
        if intent == AskIntent.NUMERIC_SERIES:
            explanation = explain_numeric_series_resolution(question, catalog.numeric_series)
            if explanation.outcome == "RESOLVED" and explanation.resolved is not None:
                return (
                    [explanation.resolved.normalized_column],
                    [explanation.resolved.normalized_row_key],
                    explanation.resolved,
                )
            if explanation.outcome == "MULTIPLE_COLUMNS":
                return (
                    AskPlanReason.AMBIGUOUS_METRIC,
                    "More than one metric matches the question "
                    f"({self._candidates_text(explanation.column_candidates)}); "
                    "name exactly one metric.",
                )
            if explanation.outcome == "MULTIPLE_ROWS":
                return (
                    AskPlanReason.AMBIGUOUS_ENTITY,
                    "More than one entity carries that metric "
                    f"({self._candidates_text(explanation.row_candidates)}); "
                    "name exactly one entity.",
                )
            if explanation.outcome == "ROW_NOT_FOUND":
                return (
                    AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
                    "The named entity does not match any deterministic numeric series for "
                    f"{self._candidates_text(explanation.column_candidates)} in the selected "
                    "family and "
                    "edition scope. This does not establish that it is absent from the "
                    "documents.",
                )
            return (
                AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
                "No matching authoritative numeric series was found in the selected family "
                "and edition scope. This does not establish that the requested values are "
                "absent from the documents.",
            )
        if intent in {AskIntent.PAIRWISE_CHANGE, AskIntent.MULTI_EDITION_EVOLUTION}:
            words = question_words(question)
            content = (
                question_terms(question) - CHANGE - PAIRWISE_ANALYTICAL - UNRESOLVED_REFERENCES
            )
            if words & UNRESOLVED_REFERENCES and not content:
                return (
                    AskPlanReason.UNRESOLVED_REFERENCE,
                    "The question refers to something CorpusDelta cannot resolve without "
                    "context. Name the topic, section, table, or metric explicitly.",
                )
        return ([], [], None)

    # -- failures -----------------------------------------------------------------------

    @staticmethod
    def _failed(
        intent: AskIntent,
        authority: AskAuthorityKind,
        scope_kind: AskTemporalScopeKind,
        catalog: AskPlannerCatalog,
        requested: list[int],
        reason: AskPlanReason,
        message: str,
        resolved: list[int] | None,
    ) -> AskPlan:
        resolved_years = resolved or []
        return AskPlan(
            intent=intent,
            intent_label=INTENT_LABELS[intent],
            authority=authority,
            authority_label=AUTHORITY_LABELS[authority],
            temporal_scope=scope_kind,
            temporal_scope_label=TEMPORAL_SCOPE_LABELS[scope_kind],
            family_key=catalog.family_key,
            requested_editions=requested,
            resolved_editions=resolved_years,
            document_ids=catalog.document_ids_for(resolved_years),
            status=(
                AskPlanStatus.CLARIFICATION_REQUIRED
                if reason in CLARIFICATION_REASONS
                else AskPlanStatus.UNSUPPORTED
            ),
            reason=reason,
            actionable_message=message,
        )
