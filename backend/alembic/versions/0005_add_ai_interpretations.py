"""Add evidence-grounded AI interpretation persistence.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "comparison_interpretations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("comparison_id", sa.UUID(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("supersedes_interpretation_id", sa.UUID()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("processing_phase", sa.String(32)),
        sa.Column("deterministic_input_fingerprint", sa.String(64)),
        sa.Column("interpretation_config_fingerprint", sa.String(64)),
        sa.Column("requested_model", sa.String(255), nullable=False),
        sa.Column("canonical_model", sa.String(255)),
        sa.Column("model_digest", sa.String(64)),
        sa.Column("prompt_contract_version", sa.Integer(), nullable=False),
        sa.Column("output_schema_version", sa.Integer(), nullable=False),
        sa.Column("packet_format_version", sa.Integer(), nullable=False),
        sa.Column("selection_version", sa.Integer(), nullable=False),
        sa.Column("temperature", sa.Float(), nullable=False),
        sa.Column("thinking_level", sa.String(16), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column("celery_task_id", sa.String(255)),
        sa.Column("processing_attempt_id", sa.UUID()),
        sa.Column("synthesis", postgresql.JSONB(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint(
            "status IN ('PENDING','PROCESSING','READY','FAILED')",
            name="ck_comparison_interpretations_status",
        ),
        sa.CheckConstraint(
            "processing_phase IS NULL OR processing_phase IN ('PACKET_ANALYSIS','SYNTHESIS')",
            name="ck_comparison_interpretations_phase",
        ),
        sa.CheckConstraint(
            "NOT is_current OR status = 'READY'",
            name="ck_comparison_interpretations_current_ready",
        ),
        sa.ForeignKeyConstraint(["comparison_id"], ["comparisons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["supersedes_interpretation_id"],
            ["comparison_interpretations.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_comparison_interpretations_comparison_id",
        "comparison_interpretations",
        ["comparison_id"],
    )
    op.create_index(
        "ix_comparison_interpretations_status", "comparison_interpretations", ["status"]
    )
    op.create_index(
        "ix_comparison_interpretations_created_at",
        "comparison_interpretations",
        ["created_at"],
    )
    op.create_index(
        "ix_comparison_interpretations_model_digest",
        "comparison_interpretations",
        ["canonical_model", "model_digest"],
    )
    op.create_index(
        "uq_comparison_interpretations_current",
        "comparison_interpretations",
        ["comparison_id"],
        unique=True,
        postgresql_where=sa.text("is_current IS TRUE"),
    )
    op.create_index(
        "uq_comparison_interpretations_active_candidate",
        "comparison_interpretations",
        ["comparison_id"],
        unique=True,
        postgresql_where=sa.text("is_current IS FALSE AND status IN ('PENDING','PROCESSING')"),
    )

    op.create_table(
        "interpretation_packets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("interpretation_id", sa.UUID(), nullable=False),
        sa.Column("packet_key", sa.String(255), nullable=False),
        sa.Column("packet_type", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("primary_comparison_item_id", sa.UUID()),
        sa.Column("included_comparison_item_ids", postgresql.JSONB(), nullable=False),
        sa.Column("allowed_evidence_ids", postgresql.JSONB(), nullable=False),
        sa.Column("packet_input_fingerprint", sa.String(64), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint(
            "packet_type IN ('SECTION','TABLE_GROUP','ADDED_REMOVED','UNRESOLVED')",
            name="ck_interpretation_packets_type",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','PROCESSING','READY','FAILED')",
            name="ck_interpretation_packets_status",
        ),
        sa.ForeignKeyConstraint(
            ["interpretation_id"], ["comparison_interpretations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["primary_comparison_item_id"], ["comparison_items.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "interpretation_id", "packet_key", name="uq_interpretation_packets_key"
        ),
    )
    op.create_index(
        "ix_interpretation_packets_interpretation",
        "interpretation_packets",
        ["interpretation_id"],
    )
    op.create_index(
        "ix_interpretation_packets_status",
        "interpretation_packets",
        ["interpretation_id", "status"],
    )


def downgrade() -> None:
    op.drop_table("interpretation_packets")
    op.drop_table("comparison_interpretations")
