"""Descriptor catalog for Ask planning.

The catalog exposes only descriptive metadata already owned by deterministic
authority (READY documents, temporal plan editions and pairs, numeric series
identities, lineage availability, structured table availability). It never runs
pattern, ranking, series, pairwise, or retrieval analysis.
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from corpusdelta.core.config import Settings
from corpusdelta.models.document import Document, DocumentTable
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.schemas.ask import AskResolvedScope, AskScopeMode
from corpusdelta.schemas.temporal_analysis import FamilyTemporalAnalysis
from corpusdelta.schemas.temporal_lineage import NumericTemporalSeries
from corpusdelta.services.comparison_identity import comparison_config_fingerprint
from corpusdelta.services.temporal_plan import TemporalPlanService

STRUCTURED_TABLE_HEADERS = {"recommendation", "who", "by when"}


@dataclass(frozen=True)
class AskEditionDescriptor:
    year: int
    document_id: uuid.UUID


@dataclass(frozen=True)
class AskPlannerCatalog:
    mode: AskScopeMode
    family_key: str | None
    editions: tuple[AskEditionDescriptor, ...]
    family_years: tuple[int, ...] = ()
    ready_pairs: Mapping[tuple[int, int], uuid.UUID] = field(default_factory=dict)
    numeric_series: tuple[NumericTemporalSeries, ...] = ()
    structural_lineage_available: bool = False
    structured_table_available: bool = False
    temporal_available: bool = False

    @property
    def years(self) -> tuple[int, ...]:
        return tuple(sorted({item.year for item in self.editions}))

    @property
    def numeric_identities(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            sorted(
                {(item.normalized_row_key, item.normalized_column) for item in self.numeric_series}
            )
        )

    def document_ids_for(self, years: Sequence[int]) -> list[uuid.UUID]:
        wanted = set(years)
        return [
            item.document_id
            for item in sorted(
                self.editions, key=lambda value: (value.year, str(value.document_id))
            )
            if item.year in wanted
        ]


def structured_tables_available(session: Session, documents: Sequence[Document]) -> bool:
    """Return whether any scoped table carries the structured headers Ask can query."""

    if not documents:
        return False
    rows = session.scalars(
        select(DocumentTable.headers).where(
            DocumentTable.document_id.in_([item.id for item in documents])
        )
    )
    for headers in rows:
        normalized = {
            re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip() for value in headers or []
        }
        if normalized & STRUCTURED_TABLE_HEADERS:
            return True
    return False


def build_planner_catalog(
    session: Session,
    settings: Settings,
    *,
    scope: AskResolvedScope,
    documents: Sequence[Document],
    temporal: FamilyTemporalAnalysis | None,
    explicit_pair: tuple[int, int] | None = None,
    check_structured_tables: bool = False,
) -> AskPlannerCatalog:
    allowed_ids = {item.id for item in documents}
    ready_pairs: dict[tuple[int, int], uuid.UUID] = {}
    family_years: tuple[int, ...] = ()
    numeric_series: tuple[NumericTemporalSeries, ...] = ()
    lineage_available = False
    if temporal is not None:
        family_years = tuple(sorted(item.year for item in temporal.timeline.editions))
        for pair in temporal.timeline.pairs:
            if (
                pair.comparison_state == "READY"
                and pair.comparison_id is not None
                and pair.source_document_id in allowed_ids
                and pair.target_document_id in allowed_ids
            ):
                ready_pairs[(pair.source_year, pair.target_year)] = pair.comparison_id
        numeric_series = tuple(
            item
            for item in temporal.lineage.numeric_series
            if all(point.document_id in allowed_ids for point in item.points)
        )
        lineage_available = bool(temporal.lineage.structural_lineages)
        if explicit_pair is not None and explicit_pair not in ready_pairs:
            _resolve_explicit_pair(
                session, settings, temporal, explicit_pair, allowed_ids, ready_pairs
            )
    return AskPlannerCatalog(
        mode=scope.mode,
        family_key=scope.family_key,
        editions=tuple(
            AskEditionDescriptor(year=item.year, document_id=item.id) for item in documents
        ),
        family_years=family_years,
        ready_pairs=ready_pairs,
        numeric_series=numeric_series,
        structural_lineage_available=lineage_available,
        structured_table_available=(
            structured_tables_available(session, documents) if check_structured_tables else False
        ),
        temporal_available=temporal is not None,
    )


def _resolve_explicit_pair(
    session: Session,
    settings: Settings,
    temporal: FamilyTemporalAnalysis,
    explicit_pair: tuple[int, int],
    allowed_ids: set[uuid.UUID],
    ready_pairs: dict[tuple[int, int], uuid.UUID],
) -> None:
    """Resolve a non-adjacent pair only through an existing READY comparison identity."""

    editions = {item.year: item for item in temporal.timeline.editions}
    source = editions.get(explicit_pair[0])
    target = editions.get(explicit_pair[1])
    if source is None or target is None:
        return
    if source.document_id not in allowed_ids or target.document_id not in allowed_ids:
        return
    pair = TemporalPlanService._pair(
        ComparisonRepository(session), source, target, comparison_config_fingerprint(settings)
    )
    if pair.comparison_state == "READY" and pair.comparison_id is not None:
        ready_pairs[explicit_pair] = pair.comparison_id
