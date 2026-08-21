import uuid
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from corpusdelta.models.comparison import Comparison, ComparisonItem
from corpusdelta.models.document import Document


class ComparisonRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, comparison_id: uuid.UUID, *, for_update: bool = False) -> Comparison | None:
        statement = select(Comparison).where(Comparison.id == comparison_id)
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def find_identity(
        self,
        *,
        source_document_id: uuid.UUID,
        target_document_id: uuid.UUID,
        config_fingerprint: str,
        source_snapshot: str,
        target_snapshot: str,
    ) -> Comparison | None:
        return self.session.scalar(
            select(Comparison).where(
                Comparison.source_document_id == source_document_id,
                Comparison.target_document_id == target_document_id,
                Comparison.comparison_type == "TEMPORAL",
                Comparison.comparison_config_fingerprint == config_fingerprint,
                Comparison.source_snapshot_fingerprint == source_snapshot,
                Comparison.target_snapshot_fingerprint == target_snapshot,
            )
        )

    def exists_for_pair(self, source_document_id: uuid.UUID, target_document_id: uuid.UUID) -> bool:
        return (
            self.session.scalar(
                select(Comparison.id)
                .where(
                    Comparison.source_document_id == source_document_id,
                    Comparison.target_document_id == target_document_id,
                    Comparison.comparison_type == "TEMPORAL",
                )
                .limit(1)
            )
            is not None
        )

    def list_comparisons(
        self,
        *,
        offset: int,
        limit: int,
        status: str | None,
        document_id: uuid.UUID | None,
        comparison_type: str | None,
        family_key: str | None,
        year: int | None,
    ) -> tuple[list[Comparison], int]:
        filters = []
        if status:
            filters.append(Comparison.status == status)
        if document_id:
            filters.append(
                or_(
                    Comparison.source_document_id == document_id,
                    Comparison.target_document_id == document_id,
                )
            )
        if comparison_type:
            filters.append(Comparison.comparison_type == comparison_type)
        if family_key:
            filters.append(
                Comparison.source_document_id.in_(
                    select(Document.id).where(Document.family_key == family_key)
                )
            )
        if year:
            filters.append(
                or_(
                    Comparison.source_document_id.in_(
                        select(Document.id).where(Document.year == year)
                    ),
                    Comparison.target_document_id.in_(
                        select(Document.id).where(Document.year == year)
                    ),
                )
            )
        base = select(Comparison).where(*filters)
        items = list(
            self.session.scalars(
                base.order_by(Comparison.created_at.desc()).offset(offset).limit(limit)
            )
        )
        total = (
            self.session.scalar(select(func.count()).select_from(Comparison).where(*filters)) or 0
        )
        return items, total

    def items(
        self,
        comparison_id: uuid.UUID,
        *,
        offset: int,
        limit: int,
        item_type: str | None,
        change_type: str | None,
        alignment_method: str | None,
    ) -> tuple[list[ComparisonItem], int]:
        filters = [ComparisonItem.comparison_id == comparison_id]
        if item_type:
            filters.append(ComparisonItem.item_type == item_type)
        if change_type:
            filters.append(ComparisonItem.change_type == change_type)
        if alignment_method:
            filters.append(ComparisonItem.alignment_method == alignment_method)
        statement = select(ComparisonItem).where(*filters)
        items = list(
            self.session.scalars(
                statement.options(selectinload(ComparisonItem.evidence))
                .order_by(ComparisonItem.ordinal, ComparisonItem.id)
                .offset(offset)
                .limit(limit)
            )
        )
        total = (
            self.session.scalar(select(func.count()).select_from(ComparisonItem).where(*filters))
            or 0
        )
        return items, total

    def all_items_with_evidence(self, comparison_id: uuid.UUID) -> list[ComparisonItem]:
        """Load the complete deterministic M4 authority for downstream analysis."""
        return list(
            self.session.scalars(
                select(ComparisonItem)
                .where(ComparisonItem.comparison_id == comparison_id)
                .options(selectinload(ComparisonItem.evidence))
                .order_by(ComparisonItem.ordinal, ComparisonItem.id)
            )
        )

    def add_all(self, items: Sequence[ComparisonItem]) -> None:
        self.session.add_all(items)
