import json
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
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
    AskTableProjection,
    AskValidation,
    AskValidationState,
)
from corpusdelta.schemas.temporal_analysis import FamilyTemporalAnalysis
from corpusdelta.services.analysis_llm import (
    AnalysisLLMError,
    AnalysisMessage,
    OllamaAnalysisClient,
)
from corpusdelta.services.ask_analytics import AskAnalyticsService
from corpusdelta.services.ask_temporal_analytics import (
    AskTemporalAnalyticsService,
    ResolvedNumericSeries,
    ResolvedTemporalPattern,
    ResolvedTemporalRanking,
    has_numeric_series_overlap,
    resolve_numeric_series,
    resolve_temporal_pattern,
    resolve_temporal_ranking,
)
from corpusdelta.services.embeddings import (
    EmbeddingError,
    OllamaEmbeddingClient,
    configuration_fingerprint,
    render_query_input,
)
from corpusdelta.services.temporal_lineage import TemporalLineageService
from corpusdelta.services.temporal_plan import TemporalPlanService

_WORD = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9])\d+(?:[./-]\d+)+(?![A-Za-z0-9])|(?<![A-Za-z0-9])\d+(?:\.\d+)?%?(?![A-Za-z0-9])"
)
_SIGNED_CHANGE = re.compile(r"(?<![\w.])[+-]\d+(?:\.\d+)?(?:\s+percentage points)?", re.I)
_STOP = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "to",
    "of",
    "in",
    "is",
    "are",
    "was",
    "were",
    "what",
    "which",
    "who",
    "how",
    "did",
    "do",
    "does",
    "from",
    "for",
    "had",
    "has",
    "have",
    "involve",
    "involves",
    "with",
    "across",
    "available",
    "edition",
    "editions",
    "report",
    "reports",
}
_CHANGE = {
    "change",
    "changed",
    "changes",
    "compare",
    "compared",
    "comparing",
    "comparison",
    "differ",
    "difference",
    "modified",
    "added",
    "removed",
}
_PAIRWISE_ANALYTICAL = {
    "increase",
    "increased",
    "decrease",
    "decreased",
    "higher",
    "lower",
    "more",
    "fewer",
    "largest",
    "smallest",
    "both",
    "either",
    "while",
    "mixed",
}
_EVOLUTION = {"evolve", "evolved", "evolution", "over", "trend", "trajectory", "across"}
_TEMPORAL_NUMERIC = _EVOLUTION | {
    "consistently",
    "direction",
    "reversal",
    "reversed",
    "increase",
    "increased",
    "decrease",
    "decreased",
}
_NUMERIC = {
    "metric",
    "value",
    "values",
    "number",
    "numeric",
    "rate",
    "percentage",
    "percent",
    "score",
    "total",
    "increase",
    "decrease",
    "trend",
}
_TABLE_CUES = {
    "who",
    "responsible",
    "responsibility",
    "deadline",
    "deadlines",
    "due",
    "recommendation",
    "recommendations",
    "organization",
    "organisation",
}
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


def question_terms(question: str) -> set[str]:
    return {
        word.casefold()
        for word in _WORD.findall(question)
        if len(word) > 2 and word.casefold() not in _STOP and not word.isdigit()
    }


def route_question(
    question: str,
    *,
    selected_years: list[int],
    available_years: list[int],
    numeric_series_labels: list[str],
    numeric_series_resolved: bool | None = None,
    targeted_numeric_temporal: bool | None = None,
    temporal_pattern_requested: bool = False,
    temporal_ranking_requested: bool = False,
) -> AskAnswerType:
    words = {word.casefold() for word in _WORD.findall(question)}
    years_in_question = {int(value) for value in re.findall(r"\b(?:19|20)\d{2}\b", question)}
    report_years = sorted(year for year in available_years if year in years_in_question)
    # Years named in the question are the strongest routing signal.  The
    # resolved family scope may contain every edition, but that must not turn a
    # two-edition change question into a corpus-wide temporal question.
    terms = question_terms(question)
    numeric_match = (
        numeric_series_resolved
        if numeric_series_resolved is not None
        else any(terms & question_terms(label) for label in numeric_series_labels)
    )
    effective_years = report_years or selected_years
    if not effective_years and (
        words & _EVOLUTION
        or (len(available_years) >= 3 and numeric_match and words & _TEMPORAL_NUMERIC)
    ):
        effective_years = available_years
    if words & (_CHANGE | _PAIRWISE_ANALYTICAL) and len(effective_years) == 2:
        return AskAnswerType.PAIRWISE_CHANGE
    if len(effective_years) >= 3 and (
        temporal_ranking_requested
        or temporal_pattern_requested
        or (numeric_match and words & _TEMPORAL_NUMERIC)
        or targeted_numeric_temporal is True
    ):
        return AskAnswerType.NUMERIC_TEMPORAL
    if words & _EVOLUTION or len(effective_years) >= 3:
        return AskAnswerType.TEMPORAL_EVOLUTION
    return AskAnswerType.DOCUMENT_EVIDENCE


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
        documents, scope = self._resolve_scope(session, request)
        self._document_lookup = {document.id: document for document in documents}
        temporal = self._temporal(session, scope.family_key) if scope.family_key else None
        available_years = sorted({document.year for document in documents})
        numeric_labels = (
            [
                f"{item.normalized_row_key} {item.normalized_column}"
                for item in temporal.lineage.numeric_series
            ]
            if temporal
            else []
        )
        resolution = (
            resolve_numeric_series(request.question, temporal.lineage.numeric_series)
            if temporal
            else None
        )
        pattern_resolution = resolve_temporal_pattern(request.question)
        ranking_resolution = resolve_temporal_ranking(request.question)
        words = {word.casefold() for word in _WORD.findall(request.question)}
        targeted_numeric_temporal = bool(
            temporal
            and len(available_years) >= 3
            and words & _TEMPORAL_NUMERIC
            and (
                resolution is not None
                or words & _NUMERIC
                or has_numeric_series_overlap(request.question, temporal.lineage.numeric_series)
            )
        )
        answer_type = route_question(
            request.question,
            selected_years=request.scope.years,
            available_years=available_years,
            numeric_series_labels=numeric_labels,
            numeric_series_resolved=resolution is not None,
            targeted_numeric_temporal=targeted_numeric_temporal,
            temporal_pattern_requested=(
                pattern_resolution.pattern is not None or pattern_resolution.invalid
            ),
            temporal_ranking_requested=(
                ranking_resolution.intent is not None or ranking_resolution.invalid
            ),
        )
        authority = AskAuthority(answer_type=answer_type, scope=scope)
        if answer_type == AskAnswerType.PAIRWISE_CHANGE:
            self._pairwise_authority(session, request.question, temporal, authority)
        elif answer_type == AskAnswerType.TEMPORAL_EVOLUTION:
            self._temporal_authority(session, request.question, temporal, authority)
        elif answer_type == AskAnswerType.NUMERIC_TEMPORAL:
            self._numeric_authority(
                session,
                request.question,
                temporal,
                authority,
                resolution=resolution,
                pattern_resolution=pattern_resolution,
                ranking_resolution=ranking_resolution,
            )
        else:
            self._document_authority(session, request.question, documents, authority)
            if (
                {word.casefold() for word in _WORD.findall(request.question)} & _NUMERIC
                and temporal
                and not temporal.lineage.numeric_series
            ):
                authority.limitations.append(
                    "No authoritative numeric temporal series matches this question; "
                    "no metric trend was inferred."
                )

        if not authority.citations:
            return AskResponse(
                status=AskStatus.INSUFFICIENT_AUTHORITY,
                answer_type=answer_type,
                answer=None,
                scope=scope,
                citations=[],
                deterministic_facts=authority.facts,
                supporting_evidence=[],
                limitations=authority.limitations
                + ["CorpusDelta could not find bounded authority that supports an answer."],
                validation=AskValidation(state=AskValidationState.VALIDATED),
                analysis=authority.analysis,
            )
        return self._synthesize(request.question, authority)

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
        if scope.years:
            statement = statement.where(Document.year.in_(scope.years))
        documents = list(session.scalars(statement.order_by(Document.year, Document.id)))
        if scope.mode == AskScopeMode.DOCUMENTS and len(documents) != len(set(scope.document_ids)):
            raise ValueError("One or more selected documents are unavailable or not READY")
        if not documents:
            raise ValueError("No READY documents exist in the selected scope")
        resolved = AskResolvedScope(
            mode=scope.mode,
            family_key=family_key,
            document_ids=[item.id for item in documents],
            years=sorted({item.year for item in documents}),
        )
        return documents, resolved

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
        temporal: FamilyTemporalAnalysis | None,
        authority: AskAuthority,
    ) -> None:
        if not temporal:
            authority.limitations.append("No current temporal plan is available for this family.")
            return
        question_years = {int(value) for value in re.findall(r"\b(?:19|20)\d{2}\b", question)}
        available_years = {edition.year for edition in temporal.timeline.editions}
        years = sorted(question_years & available_years)
        if len(years) != 2:
            years = authority.scope.years
        pair = next(
            (
                item
                for item in temporal.timeline.pairs
                if item.comparison_state == "READY"
                and item.source_year in years
                and item.target_year in years
            ),
            None,
        )
        if not pair or not pair.comparison_id:
            authority.limitations.append(
                "No READY deterministic comparison exists for the selected editions."
            )
            return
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
                authority.limitations.append(
                    "The analytical response row population is explicitly bounded; coverage "
                    "reports the complete eligible population and omitted rows."
                )
            return
        selected = self._rank_items(question, items)[: self.settings.ask_max_comparison_items]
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
        pattern_resolution: ResolvedTemporalPattern | None = None,
        ranking_resolution: ResolvedTemporalRanking | None = None,
    ) -> None:
        if not temporal:
            authority.limitations.append(
                "No deterministic numeric temporal authority is available."
            )
            return
        service = AskTemporalAnalyticsService()
        if ranking_resolution and ranking_resolution.invalid:
            authority.limitations.append(
                "The temporal ranking request is unsupported, conflicting, or ambiguous; "
                "no ranking was guessed."
            )
            return
        if pattern_resolution and pattern_resolution.invalid:
            authority.limitations.append(
                "The temporal pattern request is conflicting or ambiguous; no pattern was guessed."
            )
            return
        if ranking_resolution and ranking_resolution.intent is not None:
            projection = service.build_ranking(
                session,
                temporal,
                ranking_resolution.intent,
                question,
                self._document_lookup,
                max_rows=self.settings.ask_max_analysis_rows,
            )
        elif pattern_resolution and pattern_resolution.pattern is not None:
            projection = service.build_pattern(
                session,
                temporal,
                pattern_resolution.pattern,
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
                "No matching authoritative M5 numeric series was found in the selected "
                "family and edition scope. This does not establish that the requested "
                "entity or metric is absent from the documents."
            )
            return
        authority.analysis = projection.analysis
        authority.citations.extend(projection.citations)
        authority.facts.extend(projection.facts)
        authority.limitations.extend(projection.limitations)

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

    def _synthesize(self, question: str, authority: AskAuthority) -> AskResponse:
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
        )
        if analytical_table is not None:
            payload = self._analytical_model_packet(
                question,
                authority,
                analytical_table,
                model_citations,
                alias_by_id,
            )
            bounded_facts = []
            bounded_authority.facts = []
            rendered_size = len(json.dumps(payload, sort_keys=True, default=str))
            logger.info(
                "ask analytical model packet characters=%d rows=%d citations=%d",
                rendered_size,
                len(payload["rows"]),
                len(payload["citations"]),
            )
        elif temporal_analysis is not None:
            payload = self._temporal_model_packet(
                question,
                temporal_analysis,
                model_citations,
                alias_by_id,
            )
            rendered_size = len(json.dumps(payload, sort_keys=True, default=str))
            logger.info(
                "ask temporal model packet characters=%d segments=%d citations=%d",
                rendered_size,
                len(payload["segments"]),
                len(payload["citations"]),
            )
        elif pattern_analysis is not None:
            payload = self._temporal_pattern_model_packet(
                question,
                pattern_analysis,
                model_citations,
                alias_by_id,
            )
            rendered_size = len(json.dumps(payload, sort_keys=True, default=str))
            logger.info(
                "ask temporal pattern model packet characters=%d matches=%d citations=%d",
                rendered_size,
                len(payload["matches"]),
                len(payload["citations"]),
            )
        elif ranking_analysis is not None:
            payload = self._temporal_ranking_model_packet(
                question,
                ranking_analysis,
                model_citations,
                alias_by_id,
            )
            rendered_size = len(json.dumps(payload, sort_keys=True, default=str))
            logger.info(
                "ask temporal ranking model packet characters=%d matches=%d citations=%d",
                rendered_size,
                len(payload["matches"]),
                len(payload["citations"]),
            )
        else:
            payload = {
                "question": question,
                "answer_type": authority.answer_type,
                "scope": authority.scope.model_dump(mode="json"),
                "citations": [item.model_dump(mode="json") for item in model_citations],
                "deterministic_facts": [item.model_dump(mode="json") for item in bounded_facts],
                "limitations": authority.limitations,
                "analysis": self._model_analysis(authority.analysis),
            }
        messages = [
            AnalysisMessage(
                role="system",
                content=(
                    "Answer only from the supplied CorpusDelta authority. Be concise. "
                    "Cite using citation_ids exactly. Never calculate numeric changes, "
                    "invent missing details, fill blanks, or claim continuity across a boundary. "
                    "For analytical tables, use only labeled authoritative cells and supplied "
                    "deterministic rankings; do not derive rates, rank unlike metrics, treat a "
                    "larger value as a better outcome, or claim unbounded completeness. "
                    "Write a short explanation (at most five short paragraphs or bullets). "
                    "Do not expose internal citation aliases in visible prose. "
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
                    try:
                        output = validate_ask_output(generated.output, bounded_authority)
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
        )

    def _analytical_model_packet(
        self,
        question: str,
        authority: AskAuthority,
        table: AskTableProjection,
        citations: list[AskCitation],
        alias_by_id: dict[str, str],
    ) -> dict[str, Any]:
        analysis = authority.analysis
        assert isinstance(analysis, AskNumericTableAnalysis)
        key_rows = {change.normalized_row_key for change in table.key_changes}
        ordered_rows = sorted(
            table.rows,
            key=lambda row: (row.normalized_key not in key_rows, row.normalized_key),
        )
        compact_citations = [
            {
                "citation_id": citation.citation_id,
                "document": citation.document_title,
                "year": citation.year,
                "pages": citation.page_numbers,
                "side": (citation.structured_data or {}).get("side"),
                "excerpt": citation.excerpt,
            }
            for citation in citations
        ]
        packet: dict[str, Any] = {
            "question": question,
            "source_year": analysis.source_year,
            "target_year": analysis.target_year,
            "dimension": table.dimension_labels,
            "requested_metrics": table.requested_metrics,
            "predicates": [group.model_dump(mode="json") for group in table.predicate_groups],
            "key_changes": [change.model_dump(mode="json") for change in table.key_changes],
            "coverage": table.coverage.model_dump(mode="json"),
            "limitations": authority.limitations,
            "citations": compact_citations,
            "rows": [],
        }
        for row in ordered_rows[: self.settings.ask_max_analysis_model_rows]:
            compact_row = {
                "dimension_value": row.display_label,
                "metrics": [
                    {
                        "metric": cell.metric,
                        "state": cell.state,
                        "source": cell.source_value,
                        "target": cell.target_value,
                        "absolute_delta": cell.absolute_delta_display,
                        "relative_change": cell.relative_percentage_change_display,
                        "percentage_point_delta": cell.percentage_point_delta_display,
                        "citation_ids": [
                            alias_by_id.get(f"m4:{evidence.evidence_id}")
                            for evidence in cell.evidence
                            if alias_by_id.get(f"m4:{evidence.evidence_id}")
                        ],
                    }
                    for cell in row.metrics
                ],
            }
            candidate = {**packet, "rows": [*packet["rows"], compact_row]}
            if (
                len(json.dumps(candidate, sort_keys=True, default=str))
                > self.settings.ask_max_context_characters
            ):
                break
            packet["rows"].append(compact_row)
        return packet

    def _temporal_model_packet(
        self,
        question: str,
        analysis: AskMultiEditionNumericAnalysis,
        citations: list[AskCitation],
        alias_by_id: dict[str, str],
    ) -> dict[str, Any]:
        packet: dict[str, Any] = {
            "question": question,
            "family": analysis.family_key,
            "entity": analysis.entity_label,
            "metric": analysis.metric_label,
            "coverage": analysis.coverage.model_dump(mode="json"),
            "boundaries": [item.model_dump(mode="json") for item in analysis.boundaries],
            "limitations": [
                "Each segment is independent. Never infer continuity across segments or gaps."
            ],
            "citations": [
                {
                    "citation_id": citation.citation_id,
                    "document": citation.document_title,
                    "year": citation.year,
                    "pages": citation.page_numbers,
                    "side": (citation.structured_data or {}).get("side"),
                    "excerpt": citation.excerpt[:240],
                }
                for citation in citations
            ],
            "segments": [],
        }
        remaining = self.settings.ask_max_analysis_model_rows
        for segment in analysis.segments:
            if remaining <= 0:
                break
            points: list[dict[str, Any]] = []
            for point in segment.points[:remaining]:
                candidate_point = {
                    "year": point.year,
                    "value": point.value,
                    "kind": point.numeric_kind,
                    "citation_ids": [
                        alias_by_id[citation_id]
                        for citation_id in point.citation_ids
                        if citation_id in alias_by_id
                    ],
                }
                candidate = {
                    **packet,
                    "segments": [
                        *packet["segments"],
                        {
                            "series_id": segment.series_id,
                            "trend": segment.trend,
                            "points": [*points, candidate_point],
                        },
                    ],
                }
                if (
                    len(json.dumps(candidate, sort_keys=True, default=str))
                    > self.settings.ask_max_context_characters
                ):
                    break
                points.append(candidate_point)
                remaining -= 1
            if points:
                packet["segments"].append(
                    {
                        "series_id": segment.series_id,
                        "trend": segment.trend,
                        "points": points,
                    }
                )
        return packet

    def _temporal_pattern_model_packet(
        self,
        question: str,
        analysis: AskMultiEditionPatternAnalysis,
        citations: list[AskCitation],
        alias_by_id: dict[str, str],
    ) -> dict[str, Any]:
        packet: dict[str, Any] = {
            "question": question,
            "family": analysis.family_key,
            "requested_pattern": analysis.requested_pattern,
            "metric": analysis.metric_label,
            "coverage": analysis.coverage.model_dump(mode="json"),
            "limitations": analysis.limitations,
            "citations": [
                {
                    "citation_id": citation.citation_id,
                    "document": citation.document_title,
                    "year": citation.year,
                    "pages": citation.page_numbers,
                    "side": (citation.structured_data or {}).get("side"),
                    "excerpt": citation.excerpt[:240],
                }
                for citation in citations
            ],
            "matches": [],
        }
        for match in analysis.matches[: self.settings.ask_max_analysis_model_rows]:
            compact = {
                "entity": match.entity_label,
                "metric": match.metric_label,
                "m5_trend": match.trend,
                "values": [
                    {
                        "year": point.year,
                        "value": point.value,
                        "kind": point.numeric_kind,
                        "citation_ids": [
                            alias_by_id[citation_id]
                            for citation_id in point.citation_ids
                            if citation_id in alias_by_id
                        ],
                    }
                    for point in match.segment.points
                ],
            }
            candidate = {**packet, "matches": [*packet["matches"], compact]}
            if (
                len(json.dumps(candidate, sort_keys=True, default=str))
                > self.settings.ask_max_context_characters
            ):
                break
            packet["matches"].append(compact)
        return packet

    def _temporal_ranking_model_packet(
        self,
        question: str,
        analysis: AskMultiEditionChangeRankingAnalysis,
        citations: list[AskCitation],
        alias_by_id: dict[str, str],
    ) -> dict[str, Any]:
        packet: dict[str, Any] = {
            "question": question,
            "family": analysis.family_key,
            "ranking_intent": analysis.ranking_intent,
            "metric": analysis.metric_label,
            "coverage": analysis.coverage.model_dump(mode="json"),
            "limitations": analysis.limitations,
            "citations": [
                {
                    "citation_id": citation.citation_id,
                    "document": citation.document_title,
                    "year": citation.year,
                    "pages": citation.page_numbers,
                    "side": (citation.structured_data or {}).get("side"),
                    "excerpt": citation.excerpt[:240],
                }
                for citation in citations
            ],
            "matches": [],
        }
        for match in analysis.matches[: self.settings.ask_max_analysis_model_rows]:
            compact = {
                "rank": match.rank,
                "entity": match.entity_label,
                "metric": match.metric_label,
                "first": {"year": match.first_year, "value": match.first_value},
                "latest": {"year": match.latest_year, "value": match.latest_value},
                "supplied_change": match.signed_delta_display,
                "m5_trend": match.trend,
                "citation_ids": [
                    alias_by_id[citation_id]
                    for citation_id in match.citation_ids
                    if citation_id in alias_by_id
                ],
            }
            candidate = {**packet, "matches": [*packet["matches"], compact]}
            if (
                len(json.dumps(candidate, sort_keys=True, default=str))
                > self.settings.ask_max_context_characters
            ):
                break
            packet["matches"].append(compact)
        return packet

    @staticmethod
    def _evidence_only(
        authority: AskAuthority, state: AskValidationState, issues: list[str]
    ) -> AskResponse:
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
        )

    def _model_analysis(
        self,
        analysis: (
            AskNumericTableAnalysis
            | AskMultiEditionChangeRankingAnalysis
            | AskMultiEditionNumericAnalysis
            | AskMultiEditionPatternAnalysis
            | None
        ),
    ) -> dict[str, Any] | None:
        if not isinstance(analysis, AskNumericTableAnalysis):
            return None
        remaining = self.settings.ask_max_analysis_model_rows
        payload = analysis.model_dump(mode="json")
        tables: list[dict[str, Any]] = []
        for table, table_payload in zip(analysis.tables, payload["tables"], strict=True):
            selected_rows = table.rows[:remaining]
            remaining -= len(selected_rows)
            table_payload["rows"] = [row.model_dump(mode="json") for row in selected_rows]
            tables.append(table_payload)
        payload["tables"] = tables
        return payload
