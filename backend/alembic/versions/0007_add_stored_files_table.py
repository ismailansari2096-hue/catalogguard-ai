"""Add dedicated stored_files table for PostgreSQL BYTEA / SQLite BLOB evidence storage.

Revision ID: 0007_add_stored_files_table
Revises: 0006_add_google_auth_fields
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0007_add_stored_files_table"
down_revision = "0006_add_google_auth_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "stored_files" in set(inspector.get_table_names()):
        return

    op.create_table(
        "stored_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "evidence_id",
            sa.Integer(),
            sa.ForeignKey("evidence.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("category", sa.String(30), nullable=False, server_default="evidence"),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(120), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_stored_files_owner_id", "stored_files", ["owner_id"])
    op.create_index("ix_stored_files_evidence_id", "stored_files", ["evidence_id"])
    op.create_index("ix_stored_files_category", "stored_files", ["category"])
    op.create_index("ix_stored_files_storage_key", "stored_files", ["storage_key"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_stored_files_storage_key", table_name="stored_files")
    op.drop_index("ix_stored_files_category", table_name="stored_files")
    op.drop_index("ix_stored_files_evidence_id", table_name="stored_files")
    op.drop_index("ix_stored_files_owner_id", table_name="stored_files")
    op.drop_table("stored_files")
