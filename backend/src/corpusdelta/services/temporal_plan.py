import uuid
from collections import defaultdict
from collections.abc import Callable, Sequence
from typing import Literal, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from corpusdelta.api.routes.documents import normalize_family_key
from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import Comparison, ComparisonStatus
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.schemas.temporal_plan import (
    TemporalAnalysisPlan,
    TemporalEdition,
    TemporalPair,
)
from corpusdelta.services.comparison_identity import (
    comparison_config_fingerprint,
    document_snapshot_fingerprint,
    fingerprint,
)

TEMPORAL_PLAN_VERSION = 1


class AmbiguousFamilyEditionError(ValueError):
    def __init__(self, family_key: str, year: int, document_ids: Sequence[uuid.UUID]) -> None:
        ordered_ids = tuple(sorted(document_ids, key=str))
        self.family_key = family_key
        self.year = year
        self.document_ids = ordered_ids
        rendered = ", ".join(str(item) for item in ordered_ids)
        super().__init__(
            f"Family {family_key!r} has multiple READY editions for year {year}: {rendered}"
        )


class _ComparisonLookup(Protocol):
    def find_identity(
        self,
        *,
        source_document_id: uuid.UUID,
        target_document_id: uuid.UUID,
        config_fingerprint: str,
        source_snapshot: str,
        target_snapshot: str,
    ) -> Comparison | None: ...

    def exists_for_pair(
        self, source_document_id: uuid.UUID, target_document_id: uuid.UUID
    ) -> bool: ...


SnapshotResolver = Callable[[Session, Document, Settings], tuple[str, bool]]
RepositoryFactory = Callable[[Session], _ComparisonLookup]


class TemporalPlanService:
    """Build a deterministic, read-only plan over adjacent same-family editions."""

    def __init__(
        self,
        settings: Settings,
        *,
        snapshot_resolver: SnapshotResolver = document_snapshot_fingerprint,
        repository_factory: RepositoryFactory = ComparisonRepository,
    ) -> None:
        self.settings = settings
        self.snapshot_resolver = snapshot_resolver
        self.repository_factory = repository_factory

    def build(self, session: Session, family_key: str) -> TemporalAnalysisPlan:
        normalized_family = normalize_family_key(family_key)
        documents = list(
            session.scalars(
                select(Document).where(
                    Document.family_key == normalized_family,
                    Document.status == DocumentStatus.READY.value,
                )
            )
        )
        editions = self._editions(session, normalized_family, documents)
        config_fingerprint = comparison_config_fingerprint(self.settings)
        repository = self.repository_factory(session)
        pairs = [
            self._pair(repository, source, target, config_fingerprint)
            for source, target in zip(editions, editions[1:], strict=False)
        ]
        identity = {
            "temporal_plan_version": TEMPORAL_PLAN_VERSION,
            "family_key": normalized_family,
            "editions": [edition.model_dump(mode="json") for edition in editions],
            "pairs": [pair.model_dump(mode="json") for pair in pairs],
        }
        return TemporalAnalysisPlan(
            family_key=normalized_family,
            editions=editions,
            pairs=pairs,
            temporal_plan_version=TEMPORAL_PLAN_VERSION,
            temporal_plan_fingerprint=fingerprint(identity),
        )

    def _editions(
        self, session: Session, family_key: str, documents: Sequence[Document]
    ) -> list[TemporalEdition]:
        by_year: dict[int, list[Document]] = defaultdict(list)
        for document in documents:
            if document.family_key != family_key or document.status != DocumentStatus.READY.value:
                continue
            by_year[document.year].append(document)
        for year, candidates in sorted(by_year.items()):
            if len(candidates) > 1:
                raise AmbiguousFamilyEditionError(
                    family_key, year, [candidate.id for candidate in candidates]
                )

        editions: list[TemporalEdition] = []
        for year in sorted(by_year):
            document = by_year[year][0]
            snapshot, _semantic_current = self.snapshot_resolver(session, document, self.settings)
            editions.append(
                TemporalEdition(
                    document_id=document.id,
                    year=document.year,
                    snapshot_fingerprint=snapshot,
                )
            )
        return editions

    @staticmethod
    def _pair(
        repository: _ComparisonLookup,
        source: TemporalEdition,
        target: TemporalEdition,
        config_fingerprint: str,
    ) -> TemporalPair:
        comparison = repository.find_identity(
            source_document_id=source.document_id,
            target_document_id=target.document_id,
            config_fingerprint=config_fingerprint,
            source_snapshot=source.snapshot_fingerprint,
            target_snapshot=target.snapshot_fingerprint,
        )
        if comparison is not None and comparison.status == ComparisonStatus.READY.value:
            state: Literal["READY", "MISSING", "STALE_OR_INCOMPATIBLE"] = "READY"
            comparison_id = comparison.id
        elif comparison is not None or repository.exists_for_pair(
            source.document_id, target.document_id
        ):
            state = "STALE_OR_INCOMPATIBLE"
            comparison_id = None
        else:
            state = "MISSING"
            comparison_id = None
        return TemporalPair(
            source_document_id=source.document_id,
            source_year=source.year,
            target_document_id=target.document_id,
            target_year=target.year,
            source_snapshot_fingerprint=source.snapshot_fingerprint,
            target_snapshot_fingerprint=target.snapshot_fingerprint,
            comparison_config_fingerprint=config_fingerprint,
            comparison_id=comparison_id,
            comparison_state=state,
        )
