"""Add temporal comparison persistence.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("document_tables", sa.Column("section_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_document_tables_section_id",
        "document_tables",
        "document_sections",
        ["section_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_document_tables_section_id", "document_tables", ["section_id"])
    op.execute(
        """
        UPDATE document_tables AS table_row
        SET section_id = candidate.section_id
        FROM (
            SELECT table_row.id AS table_id, (array_agg(chunk.section_id))[1] AS section_id
            FROM document_tables AS table_row
            JOIN document_chunks AS chunk
              ON chunk.document_id = table_row.document_id
             AND chunk.section_id IS NOT NULL
             AND table_row.docling_ref IS NOT NULL
             AND chunk.doc_item_refs @> to_jsonb(ARRAY[table_row.docling_ref]::text[])
            GROUP BY table_row.id
            HAVING count(DISTINCT chunk.section_id) = 1
        ) AS candidate
        WHERE table_row.id = candidate.table_id
        """
    )

    op.create_table(
        "comparisons",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("source_document_id", sa.UUID(), nullable=False),
        sa.Column("target_document_id", sa.UUID(), nullable=False),
        sa.Column("comparison_type", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("algorithm_version", sa.Integer(), nullable=False),
        sa.Column("comparison_config_fingerprint", sa.String(64), nullable=False),
        sa.Column("source_snapshot_fingerprint", sa.String(64), nullable=False),
        sa.Column("target_snapshot_fingerprint", sa.String(64), nullable=False),
        sa.Column("semantic_fallback_available", sa.Boolean(), nullable=False),
        sa.Column("semantic_fallback_reason", sa.String(255)),
        sa.Column("processing_phase", sa.String(32)),
        sa.Column("celery_task_id", sa.String(255)),
        sa.Column("processing_attempt_id", sa.UUID()),
        sa.Column("summary", postgresql.JSONB(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint(
            "status IN ('PENDING','PROCESSING','READY','FAILED')", name="ck_comparisons_status"
        ),
        sa.CheckConstraint("comparison_type = 'TEMPORAL'", name="ck_comparisons_type"),
        sa.ForeignKeyConstraint(["source_document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_document_id",
            "target_document_id",
            "comparison_type",
            "comparison_config_fingerprint",
            "source_snapshot_fingerprint",
            "target_snapshot_fingerprint",
            name="uq_comparisons_identity",
        ),
    )
    op.create_index("ix_comparisons_status", "comparisons", ["status"])
    op.create_index("ix_comparisons_created_at", "comparisons", ["created_at"])
    op.create_index("ix_comparisons_source_document", "comparisons", ["source_document_id"])
    op.create_index("ix_comparisons_target_document", "comparisons", ["target_document_id"])

    op.create_table(
        "comparison_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("comparison_id", sa.UUID(), nullable=False),
        sa.Column("parent_item_id", sa.UUID()),
        sa.Column("item_key", sa.String(255), nullable=False),
        sa.Column("item_type", sa.String(16), nullable=False),
        sa.Column("source_section_id", sa.UUID()),
        sa.Column("target_section_id", sa.UUID()),
        sa.Column("source_table_id", sa.UUID()),
        sa.Column("target_table_id", sa.UUID()),
        sa.Column("source_chunk_id", sa.UUID()),
        sa.Column("target_chunk_id", sa.UUID()),
        sa.Column("alignment_method", sa.String(32), nullable=False),
        sa.Column("alignment_score", sa.Float()),
        sa.Column("change_type", sa.String(16), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "item_type IN ('SECTION','TABLE','NUMERIC')", name="ck_comparison_items_type"
        ),
        sa.CheckConstraint(
            "change_type IN ('UNCHANGED','MODIFIED','ADDED','REMOVED','UNRESOLVED')",
            name="ck_comparison_items_change_type",
        ),
        sa.ForeignKeyConstraint(["comparison_id"], ["comparisons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_item_id"], ["comparison_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_section_id"], ["document_sections.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["target_section_id"], ["document_sections.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["source_table_id"], ["document_tables.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["target_table_id"], ["document_tables.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_chunk_id"], ["document_chunks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["target_chunk_id"], ["document_chunks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("comparison_id", "item_key", name="uq_comparison_items_key"),
    )
    op.create_index("ix_comparison_items_comparison", "comparison_items", ["comparison_id"])
    op.create_index(
        "ix_comparison_items_filters",
        "comparison_items",
        ["comparison_id", "item_type", "change_type"],
    )

    op.create_table(
        "comparison_evidence",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("comparison_item_id", sa.UUID(), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("section_id", sa.UUID()),
        sa.Column("table_id", sa.UUID()),
        sa.Column("chunk_id", sa.UUID()),
        sa.Column("page_numbers", postgresql.JSONB(), nullable=False),
        sa.Column("doc_item_refs", postgresql.JSONB(), nullable=False),
        sa.Column("locator", postgresql.JSONB(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("side IN ('SOURCE','TARGET')", name="ck_comparison_evidence_side"),
        sa.ForeignKeyConstraint(
            ["comparison_item_id"], ["comparison_items.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["section_id"], ["document_sections.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["table_id"], ["document_tables.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_comparison_evidence_item", "comparison_evidence", ["comparison_item_id"])


def downgrade() -> None:
    op.drop_table("comparison_evidence")
    op.drop_table("comparison_items")
    op.drop_table("comparisons")
    op.drop_index("ix_document_tables_section_id", table_name="document_tables")
    op.drop_constraint("fk_document_tables_section_id", "document_tables", type_="foreignkey")
    op.drop_column("document_tables", "section_id")
