import uuid
from collections.abc import Sequence
from typing import cast
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from corpusdelta.core.config import Settings, get_settings
from corpusdelta.models.comparison import Comparison, ComparisonStatus
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.services.temporal_plan import (
    AmbiguousFamilyEditionError,
    TemporalPlanService,
)


def stable_uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-temporal-plan:{name}")


def document(
    year: int,
    *,
    name: str | None = None,
    family_key: str = "annual_report",
    status: str = DocumentStatus.READY.value,
) -> Document:
    label = name or str(year)
    return Document(
        id=stable_uuid(f"document:{label}"),
        title=f"Edition {label}",
        family_key=family_key,
        year=year,
        status=status,
        original_filename=f"{label}.pdf",
        content_type="application/pdf",
        file_size_bytes=1,
        sha256="a" * 64,
        source_path=f"{label}/source.pdf",
        extracted_metadata={},
    )


def comparison(source: Document, target: Document, *, status: str) -> Comparison:
    return Comparison(
        id=stable_uuid(f"comparison:{source.id}:{target.id}:{status}"),
        source_document_id=source.id,
        target_document_id=target.id,
        status=status,
        algorithm_version=1,
        comparison_config_fingerprint="c" * 64,
        source_snapshot_fingerprint="s" * 64,
        target_snapshot_fingerprint="t" * 64,
        summary={},
        metrics={},
    )


class FakeComparisonRepository:
    def __init__(
        self,
        exact: dict[tuple[uuid.UUID, uuid.UUID], Comparison] | None = None,
        existing: set[tuple[uuid.UUID, uuid.UUID]] | None = None,
    ) -> None:
        self.exact = exact or {}
        self.existing = existing or set()
        self.identity_calls: list[dict[str, object]] = []

    def find_identity(self, **identity: object) -> Comparison | None:
        self.identity_calls.append(identity)
        key = cast(
            tuple[uuid.UUID, uuid.UUID],
            (identity["source_document_id"], identity["target_document_id"]),
        )
        return self.exact.get(key)

    def exists_for_pair(self, source_document_id: uuid.UUID, target_document_id: uuid.UUID) -> bool:
        return (source_document_id, target_document_id) in self.existing


def build_plan(
    documents: Sequence[Document],
    *,
    snapshots: dict[uuid.UUID, str] | None = None,
    repository: FakeComparisonRepository | None = None,
    settings: Settings | None = None,
):
    session = MagicMock(spec=Session)
    session.scalars.return_value = list(documents)
    resolved_snapshots = snapshots or {item.id: str(item.year).zfill(64) for item in documents}
    repo = repository or FakeComparisonRepository()
    service = TemporalPlanService(
        settings or get_settings(),
        snapshot_resolver=lambda _session, item, _settings: (
            resolved_snapshots[item.id],
            False,
        ),
        repository_factory=lambda _session: repo,
    )
    return service.build(session, "annual_report"), repo


def test_editions_are_sorted_by_year_independent_of_database_order() -> None:
    plan, _ = build_plan([document(2026), document(2024), document(2025)])

    assert [edition.year for edition in plan.editions] == [2024, 2025, 2026]


def test_three_editions_produce_only_two_adjacent_pairs() -> None:
    plan, _ = build_plan([document(2024), document(2025), document(2026)])

    assert [(pair.source_year, pair.target_year) for pair in plan.pairs] == [
        (2024, 2025),
        (2025, 2026),
    ]
    assert all((pair.source_year, pair.target_year) != (2024, 2026) for pair in plan.pairs)


@pytest.mark.parametrize("documents", [[], [document(2025)]])
def test_zero_or_one_edition_has_no_pairs(documents: list[Document]) -> None:
    plan, _ = build_plan(documents)

    assert len(plan.editions) == len(documents)
    assert plan.pairs == []


def test_duplicate_ready_same_year_editions_fail_closed_deterministically() -> None:
    first = document(2025, name="revision-b")
    second = document(2025, name="revision-a")

    with pytest.raises(AmbiguousFamilyEditionError) as error:
        build_plan([first, second])

    assert error.value.family_key == "annual_report"
    assert error.value.year == 2025
    assert error.value.document_ids == tuple(sorted([first.id, second.id], key=str))
    assert all(str(item) in str(error.value) for item in (first.id, second.id))


def test_ready_current_m4_identity_is_reused() -> None:
    source, target = document(2024), document(2025)
    current = comparison(source, target, status=ComparisonStatus.READY.value)
    repository = FakeComparisonRepository(exact={(source.id, target.id): current})

    plan, repository = build_plan([source, target], repository=repository)

    assert plan.pairs[0].comparison_state == "READY"
    assert plan.pairs[0].comparison_id == current.id
    assert repository.identity_calls[0]["source_snapshot"] == plan.editions[0].snapshot_fingerprint
    assert repository.identity_calls[0]["target_snapshot"] == plan.editions[1].snapshot_fingerprint


def test_missing_m4_comparison_is_classified_missing() -> None:
    plan, _ = build_plan([document(2024), document(2025)])

    assert plan.pairs[0].comparison_state == "MISSING"
    assert plan.pairs[0].comparison_id is None


@pytest.mark.parametrize("exact_status", [ComparisonStatus.PENDING.value, None])
def test_nonready_or_historical_m4_comparison_is_stale_or_incompatible(
    exact_status: str | None,
) -> None:
    source, target = document(2024), document(2025)
    exact = (
        {(source.id, target.id): comparison(source, target, status=exact_status)}
        if exact_status
        else None
    )
    repository = FakeComparisonRepository(
        exact=exact,
        existing={(source.id, target.id)},
    )

    plan, _ = build_plan([source, target], repository=repository)

    assert plan.pairs[0].comparison_state == "STALE_OR_INCOMPATIBLE"
    assert plan.pairs[0].comparison_id is None


def test_same_inputs_and_different_retrieval_orders_have_same_fingerprint() -> None:
    documents = [document(2024), document(2025), document(2026)]

    first, _ = build_plan(documents)
    second, _ = build_plan(list(reversed(documents)))

    assert first == second
    assert first.temporal_plan_fingerprint == second.temporal_plan_fingerprint


def test_snapshot_change_changes_plan_fingerprint() -> None:
    documents = [document(2024), document(2025)]
    baseline, _ = build_plan(documents)
    snapshots = {item.id: str(item.year).zfill(64) for item in documents}
    snapshots[documents[1].id] = "f" * 64

    changed, _ = build_plan(documents, snapshots=snapshots)

    assert changed.temporal_plan_fingerprint != baseline.temporal_plan_fingerprint


def test_unrelated_family_and_nonready_documents_are_excluded() -> None:
    eligible = document(2025)
    unrelated = document(2024, family_key="other_report")
    processing = document(2026, status=DocumentStatus.PROCESSING.value)

    plan, _ = build_plan([processing, unrelated, eligible])

    assert [edition.document_id for edition in plan.editions] == [eligible.id]
    assert plan.pairs == []


def test_family_key_uses_existing_normalization_contract() -> None:
    service = TemporalPlanService(get_settings())
    session = MagicMock(spec=Session)

    with pytest.raises(ValueError, match="lowercase underscore slug"):
        service.build(session, "Annual Report")
