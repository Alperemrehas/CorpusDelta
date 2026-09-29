import json
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from corpusdelta.api.routes.documents import normalize_family_key
from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import ComparisonItem
from corpusdelta.models.document import Document, DocumentSection, DocumentStatus, DocumentTable
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.repositories.embeddings import EmbeddingRepository
from corpusdelta.schemas.ask import (
    AskAnswerType,
    AskCitation,
    AskDeterministicFact,
    AskModelOutput,
    AskMultiEditionChangeRankingAnalysis,
    AskMultiEditionNumericAnalysis,
    AskMultiEditionPatternAnalysis,
    AskNumericTableAnalysis,
    AskRequest,
    AskResolvedScope,
    AskResponse,
    AskScopeMode,
    AskStatus,
    AskTemporalPattern,
    AskTemporalRankingIntent,
    AskValidation,
    AskValidationState,
)
from corpusdelta.schemas.ask_answer import AskAnswerBrief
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
from corpusdelta.schemas.temporal_analysis import FamilyTemporalAnalysis
from corpusdelta.services.analysis_llm import (
    AnalysisLLMError,
    AnalysisMessage,
    OllamaAnalysisClient,
)
from corpusdelta.services.ask_analytics import AskAnalyticsService
from corpusdelta.services.ask_answer_composer import (
    EXECUTION_FAILURE_MESSAGES,
    AskAnswerComposer,
)
from corpusdelta.services.ask_descriptors import build_planner_catalog
from corpusdelta.services.ask_lexicon import TABLE_CUES as _TABLE_CUES
from corpusdelta.services.ask_lexicon import WORD as _WORD
from corpusdelta.services.ask_lexicon import question_terms
from corpusdelta.services.ask_planner import AskPlanExecution, AskPlanner, detect_intent_signals
from corpusdelta.services.ask_temporal_analytics import (
    AskTemporalAnalyticsService,
    ResolvedNumericSeries,
)
from corpusdelta.services.embeddings import (
    EmbeddingError,
    OllamaEmbeddingClient,
    configuration_fingerprint,
    render_query_input,
)
from corpusdelta.services.temporal_lineage import TemporalLineageService
from corpusdelta.services.temporal_plan import TemporalPlanService

_NUMBER = re.compile(
    r"(?<![A-Za-z0-9])\d+(?:[./-]\d+)+(?![A-Za-z0-9])|(?<![A-Za-z0-9])\d+(?:\.\d+)?%?(?![A-Za-z0-9])"
)
_SIGNED_CHANGE = re.compile(r"(?<![\w.])[+-]\d+(?:\.\d+)?(?:\s+percentage points)?", re.I)
# Model prose may only describe validated change; it may not turn change into cause,
# impact, or strategic significance unless the cited authority itself says so.
_CAUSAL_LANGUAGE = re.compile(
    r"\b(?:because|due to|caused?|led to|resulted in|driven by|as a result|impact|"
    r"strategic|significant|significantly|important|suggests|indicates|"
    r"operational improvement|improved effectiveness)\b",
    re.IGNORECASE,
)
logger = logging.getLogger(__name__)


class AskValidationError(ValueError):
    def __init__(self, issues: list[str]) -> None:
        self.issues = list(dict.fromkeys(issues))
        super().__init__("; ".join(self.issues))


@dataclass
class AskAuthority:
    answer_type: AskAnswerType
    scope: AskResolvedScope
    citations: list[AskCitation] = field(default_factory=list)
    facts: list[AskDeterministicFact] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    analysis: (
        AskNumericTableAnalysis
        | AskMultiEditionChangeRankingAnalysis
        | AskMultiEditionNumericAnalysis
        | AskMultiEditionPatternAnalysis
        | None
    ) = None
    plan: AskPlan | None = None
    brief: AskAnswerBrief | None = None
    bounded: bool = False


_ALIAS_MENTION = re.compile(
    r"\s*[\(\[]?\bcitation-\d+\b(?:\s*(?:,|and|;)\s*\bcitation-\d+\b)*[\)\]]?", re.IGNORECASE
)


def strip_citation_aliases(answer: str) -> str:
    """Remove internal citation aliases from visible prose without touching other words.

    Aliases are transport identifiers for the model; the response still maps the model's
    structured citation_ids back to full authority, so removing them from prose loses nothing.
    """

    cleaned = _ALIAS_MENTION.sub("", answer)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def validate_ask_output(output: AskModelOutput, authority: AskAuthority) -> AskModelOutput:
    allowed = {item.citation_id: item for item in authority.citations}
    issues: list[str] = []
    cited: list[AskCitation] = []
    if re.search(r"\bcitation-\d+\b", output.answer, re.IGNORECASE):
        issues.append("answer exposes an internal citation alias")
    for citation_id in output.citation_ids:
        citation = allowed.get(citation_id)
        if citation is None:
            issues.append(f"fabricated citation_id {citation_id!r}")
        else:
            cited.append(citation)
    allowed_documents = set(authority.scope.document_ids)
    allowed_years = set(authority.scope.years)
    for citation in cited:
        if citation.document_id and citation.document_id not in allowed_documents:
            issues.append(f"citation {citation.citation_id!r} is outside document scope")
        if citation.year and allowed_years and citation.year not in allowed_years:
            issues.append(f"citation {citation.citation_id!r} is outside year scope")
        if authority.answer_type == AskAnswerType.PAIRWISE_CHANGE and not citation.comparison_id:
            issues.append(f"citation {citation.citation_id!r} is not M4 pairwise authority")
        if authority.answer_type in {
            AskAnswerType.TEMPORAL_EVOLUTION,
            AskAnswerType.NUMERIC_TEMPORAL,
        } and not (citation.lineage_id or citation.numeric_series_id):
            issues.append(f"citation {citation.citation_id!r} is not M5 temporal authority")

    cited_text = " ".join(
        [citation.excerpt for citation in cited]
        + [
            json.dumps(citation.structured_data, sort_keys=True)
            for citation in cited
            if citation.structured_data
        ]
        + [fact.statement for fact in authority.facts]
        + [fact.value or "" for fact in authority.facts]
    ).casefold()
    if authority.brief is not None:
        cited_text = f"{cited_text} {' '.join(authority.brief.text_pool()).casefold()}"
    for phrase in re.findall(_CAUSAL_LANGUAGE, output.answer):
        if phrase.casefold() not in cited_text:
            issues.append(f"unsupported causal or significance language {phrase!r}")
    allowed_nonmetric_tokens = {str(year) for year in authority.scope.years}
    for citation in cited:
        if citation.year is not None:
            allowed_nonmetric_tokens.add(str(citation.year))
        allowed_nonmetric_tokens.update(str(page) for page in citation.page_numbers)
    for token in _NUMBER.findall(cited_text):
        date = re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", token)
        if date:
            year, month, day = (int(value) for value in date.groups())
            allowed_nonmetric_tokens.update(
                {
                    f"{year}/{month}/{day}",
                    f"{year}/{month:02d}/{day:02d}",
                    f"{year}-{month}-{day}",
                    f"{year}-{month:02d}-{day:02d}",
                    str(month),
                    f"{month:02d}",
                    str(day),
                    f"{day:02d}",
                }
            )
    for token in _NUMBER.findall(output.answer):
        if token.casefold() not in cited_text and token not in allowed_nonmetric_tokens:
            issues.append(f"unsupported numeric/date/identifier token {token!r}")
    if authority.answer_type == AskAnswerType.NUMERIC_TEMPORAL:
        allowed_metric_values = {
            fact.value
            for fact in authority.facts
            if fact.fact_type in {"NUMERIC_POINT", "TEMPORAL_DERIVED_CHANGE"}
            and fact.value is not None
        }
        if isinstance(authority.analysis, AskMultiEditionChangeRankingAnalysis):
            allowed_metric_values.update(
                token.removesuffix("%")
                for fact in authority.facts
                if fact.fact_type == "TEMPORAL_DERIVED_CHANGE"
                for token in _NUMBER.findall(fact.statement)
            )
        if authority.brief is not None:
            # The brief is deterministic authority-derived text (ranks, counts, values), so
            # the model may repeat any number that already appears in it.
            allowed_metric_values.update(
                token.removesuffix("%")
                for text in authority.brief.text_pool()
                for token in _NUMBER.findall(text)
            )
        for token in _NUMBER.findall(output.answer):
            plain = token.removesuffix("%")
            if (
                "/" not in token
                and "-" not in token
                and not (len(plain) == 4 and plain.isdigit())
                and plain not in allowed_metric_values
            ):
                issues.append(f"unsupported numeric temporal metric {token!r}")
        if isinstance(authority.analysis, AskMultiEditionChangeRankingAnalysis):
            allowed_signed_changes = {
                value
                for match in authority.analysis.matches
                for value in (
                    match.signed_delta_display.casefold(),
                    (
                        f"+{match.signed_delta}"
                        if not match.signed_delta.startswith("-")
                        else match.signed_delta
                    ),
                )
            }
            for token in _SIGNED_CHANGE.findall(output.answer):
                if token.casefold() not in allowed_signed_changes:
                    issues.append(f"unsupported derived temporal change {token!r}")
        temporal_analysis = (
            authority.analysis
            if isinstance(authority.analysis, AskMultiEditionNumericAnalysis)
            else None
        )
        if (
            temporal_analysis
            and (
                temporal_analysis.coverage.segment_count > 1
                or not temporal_analysis.coverage.continuity_complete
            )
            and re.search(
                r"\b(?:continuous|continuity|unbroken|throughout)\b",
                output.answer,
                re.IGNORECASE,
            )
        ):
            issues.append("numeric temporal answer crosses or obscures a lineage boundary")
    if authority.answer_type == AskAnswerType.TEMPORAL_EVOLUTION and re.search(
        r"\b(?:continuous|continuity|unbroken|throughout)\b", output.answer, re.IGNORECASE
    ):
        cited_lineages = {item.lineage_id for item in cited if item.lineage_id}
        has_boundary = any("boundar" in value.casefold() for value in authority.limitations)
        if has_boundary and len(cited_lineages) != 1:
            issues.append("temporal continuity claim crosses or obscures a lineage boundary")
    if authority.answer_type == AskAnswerType.TEMPORAL_EVOLUTION:
        sections_by_year: dict[int, set[str]] = {}
        for sentence in re.split(r"(?<=[.!?])\s+", output.answer):
            sentence_years = {int(value) for value in re.findall(r"\b(?:19|20)\d{2}\b", sentence)}
            sentence_sections = {
                value
                for value in re.findall(
                    r"\bsection\s+([0-9]+(?:\.[0-9]+)+)\b", sentence, re.IGNORECASE
                )
            }
            for year in sentence_years:
                sections_by_year.setdefault(year, set()).update(sentence_sections)
        if any(len(values) > 1 for values in sections_by_year.values()):
            issues.append("temporal answer assigns conflicting section identifiers to one year")
    if any("bounded to" in value.casefold() for value in authority.limitations) and re.search(
        r"\b(?:all|complete|every)\b", output.answer, re.IGNORECASE
    ):
        issues.append("answer claims completeness from bounded authority")
    if isinstance(authority.analysis, AskNumericTableAnalysis):
        table = next(
            (
                value
                for value in authority.analysis.tables
                if value.table_item_id == authority.analysis.selected_table_item_id
            ),
            authority.analysis.tables[0],
        )
        incomplete = table.coverage.unavailable_cells > 0 or table.coverage.truncated
        if incomplete and re.search(
            r"\b(?:all|every)\s+(?:rows?|cells?|values?)\s+"
            r"(?:are|were|is)\s+(?:available|comparable|complete)\b",
            output.answer,
            re.IGNORECASE,
        ):
            issues.append("analytical answer makes an unsupported completeness claim")
    if issues:
        raise AskValidationError(issues)
    return output


class AskService:
    def __init__(
        self,
        settings: Settings,
        *,
        embedding_client_factory: Callable[
            [Settings], OllamaEmbeddingClient
        ] = OllamaEmbeddingClient,
        analysis_client_factory: Callable[[Settings], OllamaAnalysisClient] = OllamaAnalysisClient,
    ) -> None:
        self.settings = settings
        self.embedding_client_factory = embedding_client_factory
        self.analysis_client_factory = analysis_client_factory
        self._document_lookup: dict[uuid.UUID, Document] = {}
        self._table_evidence_truncated = False

    def answer(self, session: Session, request: AskRequest) -> AskResponse:
        outer_documents, outer_scope = self._resolve_scope(session, request)
        signals = detect_intent_signals(request.question)
        temporal: FamilyTemporalAnalysis | None = None
        if signals.needs_temporal_catalog and outer_scope.family_key:
            temporal = self._temporal(session, outer_scope.family_key)
        catalog = build_planner_catalog(
            session,
            self.settings,
            scope=outer_scope,
            documents=outer_documents,
            temporal=temporal,
            explicit_pair=signals.explicit_pair if temporal is not None else None,
            check_structured_tables=signals.table_cue,
        )
        plan, execution = AskPlanner().plan_with_execution(
            request.question,
            catalog,
            scope_years=request.scope.years,
            signals=signals,
        )
        answer_type = self._answer_type(plan.authority)
        if plan.status != AskPlanStatus.READY:
            return self._plan_response(plan, answer_type, outer_scope)

        execution_documents = [
            item for item in outer_documents if item.id in set(plan.document_ids)
        ]
        execution_scope = AskResolvedScope(
            mode=outer_scope.mode,
            family_key=outer_scope.family_key,
            document_ids=[item.id for item in execution_documents],
            years=plan.resolved_editions,
        )
        self._document_lookup = {document.id: document for document in execution_documents}
        authority = AskAuthority(answer_type=answer_type, scope=execution_scope, plan=plan)
        self._execute(session, request.question, plan, execution, temporal, authority)

        authority.brief = AskAnswerComposer().compose(plan, authority)
        if not authority.citations:
            reason = self._execution_reason(plan.authority)
            message = self._execution_failure_message(plan.authority)
            failed_plan = plan.model_copy(update={"execution_reason": reason})
            authority.plan = failed_plan
            authority.brief = AskAnswerComposer().compose(failed_plan, authority)
            return AskResponse(
                status=AskStatus.INSUFFICIENT_AUTHORITY,
                answer_type=answer_type,
                answer=None,
                scope=execution_scope,
                citations=[],
                deterministic_facts=authority.facts,
                supporting_evidence=[],
                limitations=list(dict.fromkeys([*authority.limitations, message])),
                validation=AskValidation(state=AskValidationState.VALIDATED),
                analysis=authority.analysis,
                plan=failed_plan,
                brief=authority.brief,
            )
        return self._synthesize(request.question, authority)

    def _execute(
        self,
        session: Session,
        question: str,
        plan: AskPlan,
        execution: AskPlanExecution,
        temporal: FamilyTemporalAnalysis | None,
        authority: AskAuthority,
    ) -> None:
        """Dispatch to exactly one deterministic authority selected by the plan."""

        documents = [self._document_lookup[item] for item in authority.scope.document_ids]
        if plan.authority == AskAuthorityKind.PAIRWISE_COMPARISON:
            if plan.comparison_id is None or len(plan.resolved_editions) != 2:
                authority.limitations.append(
                    "No READY deterministic comparison exists for the selected editions."
                )
                return
            self._pairwise_authority(
                session,
                question,
                comparison_id=plan.comparison_id,
                source_year=plan.resolved_editions[0],
                target_year=plan.resolved_editions[1],
                authority=authority,
            )
        elif plan.authority == AskAuthorityKind.MULTI_EDITION_EVOLUTION:
            self._temporal_authority(session, question, temporal, authority)
        elif plan.authority in {
            AskAuthorityKind.NUMERIC_SERIES,
            AskAuthorityKind.PATTERN_ANALYSIS,
            AskAuthorityKind.CHANGE_RANKING,
        }:
            self._numeric_authority(
                session,
                question,
                temporal,
                authority,
                resolution=execution.resolution,
                pattern=AskTemporalPattern(plan.pattern) if plan.pattern else None,
                ranking=(
                    AskTemporalRankingIntent(plan.ranking_intent) if plan.ranking_intent else None
                ),
            )
        elif plan.authority == AskAuthorityKind.STRUCTURED_TABLE:
            self._structured_authority(session, question, documents, authority)
        else:
            self._document_authority(session, question, documents, authority)

    def _plan_response(
        self, plan: AskPlan, answer_type: AskAnswerType, scope: AskResolvedScope
    ) -> AskResponse:
        """Clarification and unsupported plans execute no retrieval, analytics, or model."""

        if plan.status == AskPlanStatus.CLARIFICATION_REQUIRED:
            status = AskStatus.CLARIFICATION_REQUIRED
        elif plan.reason in {
            AskPlanReason.AUTHORITY_NOT_AVAILABLE,
            AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
            AskPlanReason.NO_MATCHING_STRUCTURED_ROWS,
        }:
            status = AskStatus.INSUFFICIENT_AUTHORITY
        else:
            status = AskStatus.UNSUPPORTED_REQUEST
        brief = AskAnswerComposer().compose_plan_brief(plan, scope)
        return AskResponse(
            status=status,
            answer_type=answer_type,
            answer=None,
            scope=scope,
            citations=[],
            deterministic_facts=[],
            supporting_evidence=[],
            limitations=list(brief.limitations),
            validation=AskValidation(state=AskValidationState.VALIDATED),
            plan=plan,
            brief=brief,
        )

    def _resolve_scope(
        self, session: Session, request: AskRequest
    ) -> tuple[list[Document], AskResolvedScope]:
        scope = request.scope
        statement = select(Document).where(Document.status == DocumentStatus.READY.value)
        family_key: str | None = None
        if scope.mode == AskScopeMode.FAMILY:
            family_key = normalize_family_key(scope.family_key or "")
            statement = statement.where(Document.family_key == family_key)
        elif scope.mode == AskScopeMode.DOCUMENTS:
            statement = statement.where(Document.id.in_(scope.document_ids))
        documents = list(session.scalars(statement.order_by(Document.year, Document.id)))
        if scope.mode == AskScopeMode.DOCUMENTS and len(documents) != len(set(scope.document_ids)):
            raise ValueError("One or more selected documents are unavailable or not READY")
        if not documents:
            raise ValueError("No READY documents exist in the selected scope")
        if scope.mode == AskScopeMode.DOCUMENTS:
            families = {item.family_key for item in documents}
            family_key = families.pop() if len(families) == 1 else None
        resolved = AskResolvedScope(
            mode=scope.mode,
            family_key=family_key,
            document_ids=[item.id for item in documents],
            years=sorted({item.year for item in documents}),
        )
        return documents, resolved

    @staticmethod
    def _answer_type(authority: AskAuthorityKind) -> AskAnswerType:
        return {
            AskAuthorityKind.DOCUMENT_EVIDENCE: AskAnswerType.DOCUMENT_EVIDENCE,
            AskAuthorityKind.STRUCTURED_TABLE: AskAnswerType.DOCUMENT_EVIDENCE,
            AskAuthorityKind.PAIRWISE_COMPARISON: AskAnswerType.PAIRWISE_CHANGE,
            AskAuthorityKind.MULTI_EDITION_EVOLUTION: AskAnswerType.TEMPORAL_EVOLUTION,
            AskAuthorityKind.NUMERIC_SERIES: AskAnswerType.NUMERIC_TEMPORAL,
            AskAuthorityKind.PATTERN_ANALYSIS: AskAnswerType.NUMERIC_TEMPORAL,
            AskAuthorityKind.CHANGE_RANKING: AskAnswerType.NUMERIC_TEMPORAL,
        }[authority]

    @staticmethod
    def _execution_reason(authority: AskAuthorityKind) -> AskPlanReason:
        return {
            AskAuthorityKind.STRUCTURED_TABLE: AskPlanReason.NO_MATCHING_STRUCTURED_ROWS,
            AskAuthorityKind.NUMERIC_SERIES: AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
            AskAuthorityKind.PATTERN_ANALYSIS: AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
            AskAuthorityKind.CHANGE_RANKING: AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES,
        }.get(authority, AskPlanReason.AUTHORITY_NOT_AVAILABLE)

    @staticmethod
    def _execution_failure_message(authority: AskAuthorityKind) -> str:
        return EXECUTION_FAILURE_MESSAGES[authority]

    def _temporal(self, session: Session, family_key: str) -> FamilyTemporalAnalysis | None:
        try:
            plan = TemporalPlanService(self.settings).build(session, family_key)
            return FamilyTemporalAnalysis(
                family_key=plan.family_key,
                timeline=plan,
                lineage=TemporalLineageService().build(session, plan),
            )
        except ValueError:
            return None

    def _document_authority(
        self, session: Session, question: str, documents: list[Document], authority: AskAuthority
    ) -> None:
        authority.citations.extend(self._table_evidence(session, question, documents))
        if self._table_evidence_truncated:
            authority.limitations.append(
                "Structured table evidence was bounded to the highest-ranked matching rows; "
                "the answer must not claim completeness."
            )
        authority.citations.extend(self._semantic_evidence(session, question, documents))
        authority.citations = self._dedupe(authority.citations)

    def _structured_authority(
        self, session: Session, question: str, documents: list[Document], authority: AskAuthority
    ) -> None:
        """Structured table rows only; never falls back to semantic excerpts."""

        authority.citations.extend(self._table_evidence(session, question, documents))
        if self._table_evidence_truncated:
            authority.bounded = True
            authority.limitations.append(
                "Structured table evidence was bounded to the highest-ranked matching rows; "
                "additional matching rows may exist."
            )

    def _table_evidence(
        self, session: Session, question: str, documents: list[Document]
    ) -> list[AskCitation]:
        self._table_evidence_truncated = False
        words = {word.casefold() for word in _WORD.findall(question)}
        if not (words & _TABLE_CUES or re.search(r"\b(?:19|20)\d{2}\b", question)):
            return []
        terms = question_terms(question)
        content_terms = terms - _TABLE_CUES
        requested_years = set(re.findall(r"\b(?:19|20)\d{2}\b", question))
        rows = session.execute(
            select(DocumentTable, Document, DocumentSection)
            .join(Document, Document.id == DocumentTable.document_id)
            .outerjoin(DocumentSection, DocumentSection.id == DocumentTable.section_id)
            .where(DocumentTable.document_id.in_([item.id for item in documents]))
            .order_by(Document.year, DocumentTable.ordinal)
        ).all()
        candidates: list[tuple[int, AskCitation]] = []
        for table, document, section in rows:
            headers = [str(value).strip() for value in table.headers]
            normalized_headers = [
                re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip() for value in headers
            ]
            if not ({"recommendation", "who", "by when"} & set(normalized_headers)):
                continue
            for index, row in enumerate(table.structured_data):
                values = (
                    list(row)
                    if isinstance(row, list)
                    else list(row.values())
                    if isinstance(row, dict)
                    else [row]
                )
                mapping = {
                    headers[position]
                    if position < len(headers)
                    else f"column_{position + 1}": value
                    for position, value in enumerate(values)
                }
                text = " ".join(str(value) for value in values)
                haystack = (
                    f"{section.title if section else ''} {table.caption or ''} {text}".casefold()
                )
                if requested_years and not any(year in haystack for year in requested_years):
                    continue
                if content_terms and not (content_terms & question_terms(haystack)):
                    continue
                score = len(terms & question_terms(haystack))
                if requested_years and any(year in haystack for year in requested_years):
                    score += 8
                if "who" in words or "responsible" in words:
                    score += 2 if any(value == "who" for value in normalized_headers) else 0
                if words & {"deadline", "deadlines", "due"}:
                    score += 2 if "by when" in normalized_headers else 0
                if score <= 0:
                    continue
                citation = AskCitation(
                    citation_id=f"table:{table.id}:{index}",
                    authority_type="STRUCTURED_TABLE",
                    document_id=document.id,
                    document_title=document.title,
                    year=document.year,
                    page_numbers=list(range(table.page_start, table.page_end + 1))
                    if table.page_start and table.page_end
                    else [],
                    excerpt=text[:1600],
                    section_title=section.title if section else None,
                    table_id=table.id,
                    structured_data=mapping,
                )
                candidates.append((score, citation))
        candidates.sort(key=lambda item: (-item[0], item[1].year or 0, item[1].citation_id))
        self._table_evidence_truncated = len(candidates) > self.settings.ask_max_table_rows
        return [citation for _, citation in candidates[: self.settings.ask_max_table_rows]]

    def _semantic_evidence(
        self, session: Session, question: str, documents: list[Document]
    ) -> list[AskCitation]:
        client = self.embedding_client_factory(self.settings)
        try:
            model = client.resolve_model()
            query = render_query_input(self.settings, query=question)
            vector = client.embed([query], model=model).embeddings[0]
        except EmbeddingError:
            return []
        finally:
            client.close()
        items = EmbeddingRepository(session).search(
            query_embedding=vector,
            config_fingerprint=configuration_fingerprint(self.settings, model),
            input_format_version=self.settings.embedding_input_format_version,
            top_k=self.settings.ask_max_semantic_evidence,
            document_ids=[item.id for item in documents],
            family_key=None,
            year=None,
        )
        return [
            AskCitation(
                citation_id=f"chunk:{item.chunk_id}",
                authority_type="SEMANTIC_CHUNK",
                document_id=item.document_id,
                document_title=item.document_title,
                year=item.year,
                page_numbers=item.page_numbers,
                excerpt=item.raw_text[:1800],
                section_title=item.section_title,
                structured_data={
                    "similarity": item.similarity,
                    "headings": item.headings,
                    "doc_item_refs": item.doc_item_refs,
                },
            )
            for item in items
        ]

    def _pairwise_authority(
        self,
        session: Session,
        question: str,
        *,
        comparison_id: uuid.UUID,
        source_year: int,
        target_year: int,
        authority: AskAuthority,
    ) -> None:
        pair = SimpleNamespace(
            comparison_id=comparison_id, source_year=source_year, target_year=target_year
        )
        repository = ComparisonRepository(session)
        comparison = repository.get(pair.comparison_id)
        if comparison is None:
            authority.limitations.append("The selected READY comparison is unavailable.")
            return
        items = repository.all_items_with_evidence(pair.comparison_id)
        analytical = AskAnalyticsService(self.settings).project(
            session,
            question=question,
            comparison=comparison,
            items=items,
            documents=self._document_lookup,
            source_year=pair.source_year,
            target_year=pair.target_year,
        )
        if analytical is not None:
            authority.analysis = analytical.analysis
            authority.citations.extend(analytical.citations)
            authority.facts.extend(analytical.facts)
            if any(table.coverage.truncated for table in analytical.analysis.tables):
                authority.bounded = True
                authority.limitations.append(
                    "The analytical response row population is explicitly bounded; coverage "
                    "reports the complete eligible population and omitted rows."
                )
            return
        selected = self._rank_items(question, items)[: self.settings.ask_max_comparison_items]
        if len(items) > len(selected):
            authority.bounded = True
        for item in selected:
            citations = self._item_citations(item)
            authority.citations.extend(citations)
            authority.facts.append(
                AskDeterministicFact(
                    fact_id=f"m4:{item.id}",
                    fact_type=f"{item.item_type}_{item.change_type}",
                    statement=(
                        f"{pair.source_year} to {pair.target_year}: "
                        f"{item.item_type.lower()} finding is {item.change_type.lower()}."
                    ),
                    citation_ids=[value.citation_id for value in citations],
                )
            )

    def _temporal_authority(
        self,
        session: Session,
        question: str,
        temporal: FamilyTemporalAnalysis | None,
        authority: AskAuthority,
    ) -> None:
        if not temporal:
            authority.limitations.append("No deterministic temporal lineage is available.")
            return
        repository = ComparisonRepository(session)
        item_lookup: dict[uuid.UUID, ComparisonItem] = {}
        for pair in temporal.timeline.pairs:
            if pair.comparison_id:
                item_lookup.update(
                    {
                        item.id: item
                        for item in repository.all_items_with_evidence(pair.comparison_id)
                    }
                )
        ranked = []
        for lineage in temporal.lineage.structural_lineages:
            text = " ".join(
                self._item_text(item_lookup.get(point.authority.comparison_item_id))
                for point in lineage.points
            )
            ranked.append((len(question_terms(question) & question_terms(text)), lineage))
        ranked.sort(key=lambda value: (-value[0], value[1].lineage_id))
        if len(ranked) > self.settings.ask_max_temporal_lineages:
            authority.bounded = True
        for score, lineage in ranked[: self.settings.ask_max_temporal_lineages]:
            if score <= 0:
                continue
            citation_ids = []
            for point in lineage.points:
                item = item_lookup.get(point.authority.comparison_item_id)
                if item:
                    for citation in self._item_citations(item, lineage_id=lineage.lineage_id):
                        authority.citations.append(citation)
                        citation_ids.append(citation.citation_id)
            events = " → ".join(f"{event.year} {event.event_type}" for event in lineage.events)
            authority.facts.append(
                AskDeterministicFact(
                    fact_id=f"lineage:{lineage.lineage_id}",
                    fact_type="TEMPORAL_LINEAGE",
                    statement=(
                        "Lineage years "
                        f"{' → '.join(str(point.year) for point in lineage.points)}; "
                        f"events {events}."
                    ),
                    citation_ids=list(dict.fromkeys(citation_ids)),
                )
            )
            # Surface each persisted lineage event as its own fact so presentation can
            # build a timeline without parsing prose; no new analytics are computed here.
            citations_by_year: dict[int, list[str]] = {}
            for citation in authority.citations:
                if citation.lineage_id == lineage.lineage_id and citation.year is not None:
                    citations_by_year.setdefault(citation.year, []).append(citation.citation_id)
            for event in lineage.events:
                authority.facts.append(
                    AskDeterministicFact(
                        fact_id=f"lineage:{lineage.lineage_id}:{event.year}:{event.event_type}",
                        fact_type=f"LINEAGE_EVENT_{event.event_type}",
                        statement=(
                            f"{event.year}: {lineage.kind.lower()} lineage "
                            f"{event.event_type.lower().replace('_', ' ')}."
                        ),
                        value=str(event.year),
                        citation_ids=list(dict.fromkeys(citations_by_year.get(event.year, []))),
                    )
                )
        if temporal.lineage.breaks:
            authority.limitations.append(
                f"The temporal plan contains {len(temporal.lineage.breaks)} explicit "
                "lineage boundaries; no continuity is inferred across them."
            )

    def _numeric_authority(
        self,
        session: Session,
        question: str,
        temporal: FamilyTemporalAnalysis | None,
        authority: AskAuthority,
        *,
        resolution: ResolvedNumericSeries | None = None,
        pattern: AskTemporalPattern | None = None,
        ranking: AskTemporalRankingIntent | None = None,
    ) -> None:
        if not temporal:
            authority.limitations.append(
                "No deterministic numeric temporal authority is available."
            )
            return
        service = AskTemporalAnalyticsService()
        if ranking is not None:
            projection = service.build_ranking(
                session,
                temporal,
                ranking,
                question,
                self._document_lookup,
                max_rows=self.settings.ask_max_analysis_rows,
            )
        elif pattern is not None:
            projection = service.build_pattern(
                session,
                temporal,
                pattern,
                question,
                self._document_lookup,
                max_rows=self.settings.ask_max_analysis_rows,
            )
        else:
            projection = service.build(
                session,
                temporal,
                question,
                self._document_lookup,
                resolution=resolution,
            )
        if projection is None:
            authority.limitations.append(
                "No matching authoritative M5 numeric series was found in the selected family "
                "and edition scope. This does not establish that the requested values are "
                "absent from the documents."
            )
            return
        authority.analysis = projection.analysis
        authority.citations.extend(projection.citations)
        authority.facts.extend(projection.facts)
        authority.limitations.extend(projection.limitations)
        if getattr(projection.analysis.coverage, "truncated", False):
            authority.bounded = True

    def _rank_items(self, question: str, items: list[ComparisonItem]) -> list[ComparisonItem]:
        terms = question_terms(question)
        return sorted(
            items,
            key=lambda item: (
                -len(terms & question_terms(self._item_text(item))),
                item.ordinal,
                str(item.id),
            ),
        )

    @staticmethod
    def _item_text(item: ComparisonItem | None) -> str:
        if not item:
            return ""
        return (
            json.dumps(item.result, sort_keys=True, default=str)
            + " "
            + " ".join(
                json.dumps(value.snapshot, sort_keys=True, default=str) for value in item.evidence
            )
        )

    def _item_citations(
        self,
        item: ComparisonItem | None,
        *,
        lineage_id: str | None = None,
        numeric_series_id: str | None = None,
    ) -> list[AskCitation]:
        if not item:
            return []
        values = []
        for evidence in sorted(item.evidence, key=lambda value: (value.side, str(value.id))):
            excerpt = self._snapshot_text(evidence.snapshot)
            document = self._document_lookup.get(evidence.document_id)
            values.append(
                AskCitation(
                    citation_id=f"m4:{evidence.id}" + (f":{lineage_id}" if lineage_id else ""),
                    authority_type="M5_NUMERIC"
                    if numeric_series_id
                    else "M5_LINEAGE"
                    if lineage_id
                    else "M4_EVIDENCE",
                    document_id=evidence.document_id,
                    document_title=document.title if document else None,
                    year=document.year if document else None,
                    page_numbers=evidence.page_numbers,
                    excerpt=excerpt[:1800],
                    section_title=None,
                    table_id=evidence.table_id,
                    comparison_id=item.comparison_id,
                    comparison_item_id=item.id,
                    evidence_id=evidence.id,
                    lineage_id=lineage_id,
                    numeric_series_id=numeric_series_id,
                    structured_data={
                        "side": evidence.side,
                        "locator": evidence.locator,
                        "result": self._bounded_mapping(item.result),
                    },
                )
            )
        return values

    @staticmethod
    def _snapshot_text(snapshot: dict[str, Any]) -> str:
        for key in ("text_excerpt", "relevant_excerpt", "raw_value", "caption", "heading"):
            if snapshot.get(key):
                return str(snapshot[key])
        return json.dumps(snapshot, sort_keys=True, default=str)

    @staticmethod
    def _dedupe(citations: list[AskCitation]) -> list[AskCitation]:
        return list({item.citation_id: item for item in citations}.values())

    @staticmethod
    def _bounded_mapping(value: dict[str, Any], limit: int = 4000) -> dict[str, Any]:
        rendered = json.dumps(value, sort_keys=True, default=str)
        if len(rendered) <= limit:
            return value
        return {"bounded_result_excerpt": rendered[:limit], "truncated": True}

    @staticmethod
    def _ensure_plan_and_brief(authority: AskAuthority) -> None:
        """Legacy callers may hand over a bare authority; derive a plan and brief for it."""

        if authority.plan is None:
            authority.plan = AskService._legacy_plan(authority)
        if authority.brief is None:
            authority.brief = AskAnswerComposer().compose(authority.plan, authority)

    @staticmethod
    def _legacy_plan(authority: AskAuthority) -> AskPlan:
        intent, kind = {
            AskAnswerType.DOCUMENT_EVIDENCE: (
                AskIntent.DOCUMENT_LOOKUP,
                AskAuthorityKind.DOCUMENT_EVIDENCE,
            ),
            AskAnswerType.PAIRWISE_CHANGE: (
                AskIntent.PAIRWISE_CHANGE,
                AskAuthorityKind.PAIRWISE_COMPARISON,
            ),
            AskAnswerType.TEMPORAL_EVOLUTION: (
                AskIntent.MULTI_EDITION_EVOLUTION,
                AskAuthorityKind.MULTI_EDITION_EVOLUTION,
            ),
            AskAnswerType.NUMERIC_TEMPORAL: (
                AskIntent.NUMERIC_SERIES,
                AskAuthorityKind.NUMERIC_SERIES,
            ),
        }[authority.answer_type]
        if isinstance(authority.analysis, AskMultiEditionPatternAnalysis):
            intent, kind = AskIntent.TEMPORAL_PATTERN, AskAuthorityKind.PATTERN_ANALYSIS
        elif isinstance(authority.analysis, AskMultiEditionChangeRankingAnalysis):
            intent, kind = AskIntent.CHANGE_RANKING, AskAuthorityKind.CHANGE_RANKING
        scope_kind = (
            AskTemporalScopeKind.EXPLICIT_PAIR
            if len(authority.scope.years) == 2
            else AskTemporalScopeKind.MULTI_EDITION
            if len(authority.scope.years) >= 3
            else AskTemporalScopeKind.UNSPECIFIED
        )
        return AskPlan(
            intent=intent,
            intent_label=INTENT_LABELS[intent],
            authority=kind,
            authority_label=AUTHORITY_LABELS[kind],
            temporal_scope=scope_kind,
            temporal_scope_label=TEMPORAL_SCOPE_LABELS[scope_kind],
            family_key=authority.scope.family_key,
            requested_editions=list(authority.scope.years),
            resolved_editions=list(authority.scope.years),
            document_ids=list(authority.scope.document_ids),
            status=AskPlanStatus.READY,
        )

    def _synthesize(self, question: str, authority: AskAuthority) -> AskResponse:
        self._ensure_plan_and_brief(authority)
        analytical_table = None
        temporal_analysis = (
            authority.analysis
            if isinstance(authority.analysis, AskMultiEditionNumericAnalysis)
            else None
        )
        pattern_analysis = (
            authority.analysis
            if isinstance(authority.analysis, AskMultiEditionPatternAnalysis)
            else None
        )
        ranking_analysis = (
            authority.analysis
            if isinstance(authority.analysis, AskMultiEditionChangeRankingAnalysis)
            else None
        )
        if isinstance(authority.analysis, AskNumericTableAnalysis):
            analytical_table = next(
                (
                    table
                    for table in authority.analysis.tables
                    if table.table_item_id == authority.analysis.selected_table_item_id
                ),
                authority.analysis.tables[0],
            )
            selected_ids = set(analytical_table.citation_ids)
            source_citations = [
                citation for citation in authority.citations if citation.citation_id in selected_ids
            ]
        elif (
            temporal_analysis is not None
            or pattern_analysis is not None
            or ranking_analysis is not None
        ):
            selected_temporal_analysis = (
                temporal_analysis
                if temporal_analysis is not None
                else pattern_analysis
                if pattern_analysis is not None
                else ranking_analysis
            )
            assert selected_temporal_analysis is not None
            selected_ids = set(selected_temporal_analysis.citation_ids)
            source_citations = [
                citation for citation in authority.citations if citation.citation_id in selected_ids
            ]
        else:
            source_citations = authority.citations
        bounded_citations: list[AskCitation] = []
        used = 0
        for citation in source_citations:
            size = len(citation.model_dump_json())
            if bounded_citations and used + size > self.settings.ask_max_context_characters:
                break
            bounded_citations.append(citation)
            used += size
        alias_by_id = {
            item.citation_id: f"citation-{index}"
            for index, item in enumerate(bounded_citations, start=1)
        }
        original_by_alias = {alias_by_id[item.citation_id]: item for item in bounded_citations}
        validation_citations = [
            item.model_copy(update={"citation_id": alias_by_id[item.citation_id]})
            for item in bounded_citations
        ]
        model_citations = []
        for item in bounded_citations:
            update: dict[str, Any] = {"citation_id": alias_by_id[item.citation_id]}
            if authority.analysis is not None:
                update["excerpt"] = item.excerpt[:240]
                update["structured_data"] = {
                    "side": (item.structured_data or {}).get("side"),
                    "locator": (item.structured_data or {}).get("locator"),
                }
            model_citations.append(item.model_copy(update=update))
        bounded_ids = set(alias_by_id)
        bounded_facts = [
            item.model_copy(
                update={
                    "citation_ids": [
                        alias_by_id[citation_id]
                        for citation_id in item.citation_ids
                        if citation_id in bounded_ids
                    ]
                }
            )
            for item in authority.facts
            if not item.citation_ids or set(item.citation_ids) & bounded_ids
        ]
        bounded_authority = AskAuthority(
            answer_type=authority.answer_type,
            scope=authority.scope,
            citations=validation_citations,
            facts=bounded_facts,
            limitations=authority.limitations,
            analysis=authority.analysis,
            plan=authority.plan,
            brief=authority.brief,
        )
        payload = self._brief_model_packet(
            question,
            authority,
            model_citations,
            bounded_facts,
            alias_by_id,
        )
        logger.info(
            "ask answer brief model packet characters=%d findings=%d citations=%d",
            len(json.dumps(payload, sort_keys=True, default=str)),
            len(payload["brief"]["key_findings"]),
            len(payload["citations"]),
        )
        messages = [
            AnalysisMessage(
                role="system",
                content=(
                    "You receive a deterministic CorpusDelta Answer Brief. Rewrite its direct "
                    "answer and key findings as concise prose (at most five short paragraphs or "
                    "bullets). Keep every number, year, label, value, and citation exactly as "
                    "supplied. Do not add, rank, compute, classify, compare beyond the brief, "
                    "explain causes or impact, judge significance, claim continuity across a "
                    "boundary, claim completeness, or use outside knowledge. Cite using the "
                    "supplied citation_ids exactly and never expose them in visible prose. "
                    "Return structured JSON."
                ),
            ),
            AnalysisMessage(role="user", content=json.dumps(payload, sort_keys=True, default=str)),
        ]
        issues: list[str] = []
        try:
            with self.analysis_client_factory(self.settings) as client:
                model = client.resolve_model()
                for attempt in range(2):
                    generated = client.chat_structured(
                        messages,
                        model=model,
                        output_type=AskModelOutput,
                        max_output_tokens=self.settings.ask_max_output_tokens,
                        think_level="low",
                    )
                    candidate = generated.output.model_copy(
                        update={"answer": strip_citation_aliases(generated.output.answer)}
                    )
                    if not candidate.answer:
                        candidate = generated.output
                    try:
                        output = validate_ask_output(candidate, bounded_authority)
                        break
                    except AskValidationError as error:
                        issues = error.issues
                        if attempt == 1:
                            raise
                        messages.extend(
                            [
                                AnalysisMessage(
                                    role="assistant", content=generated.output.model_dump_json()
                                ),
                                AnalysisMessage(
                                    role="user",
                                    content="Repair the response. Validation issues: "
                                    + "; ".join(error.issues),
                                ),
                            ]
                        )
                else:
                    raise AskValidationError(["Grounded answer validation failed"])
        except AskValidationError as error:
            return self._evidence_only(
                authority, AskValidationState.VALIDATION_FAILED, error.issues
            )
        except AnalysisLLMError as error:
            return self._evidence_only(
                authority, AskValidationState.MODEL_UNAVAILABLE, [str(error)]
            )
        assert authority.plan is not None and authority.brief is not None
        return AskResponse(
            status=AskStatus.ANSWERED,
            answer_type=authority.answer_type,
            answer=output.answer,
            scope=authority.scope,
            citations=[original_by_alias[value] for value in output.citation_ids],
            deterministic_facts=authority.facts,
            supporting_evidence=authority.citations,
            limitations=list(dict.fromkeys(authority.limitations + output.limitations)),
            validation=AskValidation(state=AskValidationState.VALIDATED, technical_issues=issues),
            analysis=authority.analysis,
            plan=authority.plan,
            brief=authority.brief,
        )

    def _brief_model_packet(
        self,
        question: str,
        authority: AskAuthority,
        citations: list[AskCitation],
        facts: list[AskDeterministicFact],
        alias_by_id: dict[str, str],
    ) -> dict[str, Any]:
        """One bounded packet: the deterministic brief plus compact aliased citations."""

        brief = authority.brief
        assert brief is not None
        payload = brief.model_dump(mode="json")

        def aliased(values: list[str]) -> list[str]:
            return [alias_by_id[value] for value in values if value in alias_by_id]

        payload["evidence_ids"] = aliased(brief.evidence_ids)
        for finding, source in zip(payload["key_findings"], brief.key_findings, strict=True):
            finding["citation_ids"] = aliased(source.citation_ids)
        for block, source_block in zip(payload["blocks"], brief.blocks, strict=True):
            for item, source_item in zip(block["items"], source_block.items, strict=True):
                item["citation_ids"] = aliased(source_item.citation_ids)
        return {
            "question": question,
            "brief": payload,
            "citations": [
                {
                    "citation_id": item.citation_id,
                    "document": item.document_title,
                    "year": item.year,
                    "pages": item.page_numbers,
                    "excerpt": item.excerpt[:240],
                }
                for item in citations
            ],
            "facts": [item.model_dump(mode="json") for item in facts[:8]],
            "instructions": [
                "Rewrite the deterministic brief as concise prose without changing its facts, "
                "numbers, labels, salience, or citations.",
                "Do not infer cause, impact, significance, or external context.",
            ],
        }

    @staticmethod
    def _evidence_only(
        authority: AskAuthority, state: AskValidationState, issues: list[str]
    ) -> AskResponse:
        AskService._ensure_plan_and_brief(authority)
        assert authority.plan is not None and authority.brief is not None
        return AskResponse(
            status=AskStatus.EVIDENCE_ONLY,
            answer_type=authority.answer_type,
            answer=None,
            scope=authority.scope,
            citations=[],
            deterministic_facts=authority.facts,
            supporting_evidence=authority.citations,
            limitations=list(
                dict.fromkeys(
                    authority.limitations
                    + [
                        "CorpusDelta found relevant authority, but a fully validated "
                        "synthesized answer could not be produced."
                    ]
                )
            ),
            validation=AskValidation(state=state, technical_issues=issues),
            analysis=authority.analysis,
            plan=authority.plan,
            brief=authority.brief,
        )
