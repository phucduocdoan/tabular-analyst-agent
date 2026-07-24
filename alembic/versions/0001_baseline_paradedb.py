"""baseline: csv_catalog + file_index_status on ParadeDB

Revision ID: 0001_baseline_paradedb
Revises:
Create Date: 2026-07-24
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0001_baseline_paradedb"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_search")

    op.create_table(
        "csv_catalog",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Text(), nullable=False, index=True),
        sa.Column("doc_id", sa.Text(), nullable=False),
        sa.Column("csv_path", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=""),
        sa.Column("keywords", sa.ARRAY(sa.Text()), server_default="{}"),
        sa.Column("key_items", sa.ARRAY(sa.Text()), server_default="{}"),
        sa.Column("doc_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint("session_id", "doc_id", name="uq_session_doc"),
    )

    op.execute(
        "CREATE INDEX csv_catalog_embedding_hnsw ON csv_catalog USING hnsw (embedding vector_cosine_ops)"
    )
    op.execute(
        "CREATE INDEX csv_catalog_bm25 ON csv_catalog USING bm25 (id, doc_text, session_id) WITH (key_field='id')"
    )

    op.create_table(
        "file_index_status",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Text(), nullable=False, index=True),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error_msg", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("session_id", "filename", name="uq_session_filename"),
    )


def downgrade() -> None:
    op.drop_table("file_index_status")
    op.drop_table("csv_catalog")
    op.execute("DROP EXTENSION IF EXISTS pg_search")
    op.execute("DROP EXTENSION IF EXISTS vector")
