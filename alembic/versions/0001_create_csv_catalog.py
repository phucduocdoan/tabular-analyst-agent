"""create csv_catalog

Revision ID: 0001
Revises:
Create Date: 2026-07-22
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "csv_catalog",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Text(), nullable=False, index=True),
        sa.Column("doc_id", sa.Text(), nullable=False),
        sa.Column("csv_path", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=""),
        sa.Column("keywords", sa.ARRAY(sa.Text()), server_default="{}"),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint("session_id", "doc_id", name="uq_session_doc"),
    )

    op.execute(
        "CREATE INDEX ON csv_catalog USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.drop_table("csv_catalog")
    op.execute("DROP EXTENSION IF EXISTS vector")
