import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from corpusdelta.models.comparison import ComparisonEvidence, ComparisonItem
from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationPacket


class InterpretationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(
        self, interpretation_id: uuid.UUID, *, for_update: bool = False
    ) -> ComparisonInterpretation | None:
        statement = select(ComparisonInterpretation).where(
            ComparisonInterpretation.id == interpretation_id
        )
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def current_for_comparison(
        self, comparison_id: uuid.UUID, *, for_update: bool = False
    ) -> ComparisonInterpretation | None:
        statement = select(ComparisonInterpretation).where(
            ComparisonInterpretation.comparison_id == comparison_id,
            ComparisonInterpretation.is_current.is_(True),
        )
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def active_candidate_for_comparison(
        self, comparison_id: uuid.UUID, *, for_update: bool = False
    ) -> ComparisonInterpretation | None:
        statement = select(ComparisonInterpretation).where(
            ComparisonInterpretation.comparison_id == comparison_id,
            ComparisonInterpretation.is_current.is_(False),
            ComparisonInterpretation.status.in_(("PENDING", "PROCESSING")),
        )
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def latest_candidate_for_comparison(
        self,
        comparison_id: uuid.UUID,
        *,
        current_id: uuid.UUID | None = None,
        for_update: bool = False,
    ) -> ComparisonInterpretation | None:
        statement = select(ComparisonInterpretation).where(
            ComparisonInterpretation.comparison_id == comparison_id,
            ComparisonInterpretation.is_current.is_(False),
        )
        if current_id is not None:
            statement = statement.where(
                ComparisonInterpretation.supersedes_interpretation_id == current_id
            )
        statement = statement.order_by(
            ComparisonInterpretation.created_at.desc(), ComparisonInterpretation.id.desc()
        )
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement.limit(1))

    def packets(self, interpretation_id: uuid.UUID) -> list[InterpretationPacket]:
        return list(
            self.session.scalars(
                select(InterpretationPacket)
                .where(InterpretationPacket.interpretation_id == interpretation_id)
                .order_by(InterpretationPacket.sequence, InterpretationPacket.packet_key)
            )
        )

    def comparison_items(self, comparison_id: uuid.UUID) -> list[ComparisonItem]:
        return list(
            self.session.scalars(
                select(ComparisonItem)
                .where(ComparisonItem.comparison_id == comparison_id)
                .options(selectinload(ComparisonItem.evidence))
                .order_by(ComparisonItem.ordinal, ComparisonItem.id)
            )
        )

    def evidence_for_comparison(
        self, comparison_id: uuid.UUID, evidence_ids: Sequence[uuid.UUID]
    ) -> list[ComparisonEvidence]:
        if not evidence_ids:
            return []
        return list(
            self.session.scalars(
                select(ComparisonEvidence)
                .join(
                    ComparisonItem,
                    ComparisonItem.id == ComparisonEvidence.comparison_item_id,
                )
                .where(
                    ComparisonItem.comparison_id == comparison_id,
                    ComparisonEvidence.id.in_(evidence_ids),
                )
                .order_by(ComparisonEvidence.id)
            )
        )

    def add_packets(self, packets: Sequence[InterpretationPacket]) -> None:
        self.session.add_all(packets)
