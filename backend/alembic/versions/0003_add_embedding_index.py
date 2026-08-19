"""Add embedding lifecycle and chunk vectors.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column(
            "embedding_status",
            sa.String(length=16),
            server_default="PENDING",
            nullable=False,
        ),
    )
    op.add_column("documents", sa.Column("embedding_model", sa.String(length=255)))
    op.add_column("documents", sa.Column("embedding_model_digest", sa.String(length=64)))
    op.add_column("documents", sa.Column("embedding_dimension", sa.SmallInteger()))
    op.add_column("documents", sa.Column("embedding_config_fingerprint", sa.String(length=64)))
    op.add_column("documents", sa.Column("embedding_task_id", sa.String(length=255)))
    op.add_column("documents", sa.Column("embedding_attempt_id", sa.UUID()))
    op.add_column("documents", sa.Column("embedding_error_message", sa.Text()))
    op.add_column("documents", sa.Column("embedding_started_at", sa.DateTime(timezone=True)))
    op.add_column("documents", sa.Column("embedding_completed_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_documents_embedding_status",
        "documents",
        "embedding_status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED')",
    )
    op.create_index("ix_documents_embedding_status", "documents", ["embedding_status"])

    op.create_table(
        "chunk_embeddings",
        sa.Column("chunk_id", sa.UUID(), nullable=False),
        sa.Column("embedding", VECTOR(768), nullable=False),
        sa.Column("model", sa.String(length=255), nullable=False),
        sa.Column("model_digest", sa.String(length=64), nullable=False),
        sa.Column("dimension", sa.SmallInteger(), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("embedding_config_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "embedded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("dimension = 768", name="ck_chunk_embeddings_dimension"),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("chunk_id"),
    )
    op.create_index(
        "ix_chunk_embeddings_model_digest",
        "chunk_embeddings",
        ["model", "model_digest"],
    )


def downgrade() -> None:
    op.drop_table("chunk_embeddings")
    op.drop_index("ix_documents_embedding_status", table_name="documents")
    op.drop_constraint("ck_documents_embedding_status", "documents", type_="check")
    for column in (
        "embedding_completed_at",
        "embedding_started_at",
        "embedding_error_message",
        "embedding_attempt_id",
        "embedding_task_id",
        "embedding_config_fingerprint",
        "embedding_dimension",
        "embedding_model_digest",
        "embedding_model",
        "embedding_status",
    ):
        op.drop_column("documents", column)
