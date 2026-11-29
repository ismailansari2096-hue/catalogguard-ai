"""Add firebase_uid column to users table for Firebase Authentication mapping.

Revision ID: 0008_add_firebase_uid
Revises: 0007_add_stored_files_table
Create Date: 2026-11-29
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0008_add_firebase_uid"
down_revision = "0007_add_stored_files_table"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    cols = {col["name"] for col in inspector.get_columns("users")}
    if "firebase_uid" not in cols:
        op.add_column("users", sa.Column("firebase_uid", sa.String(128), nullable=True))
    indexes = {idx["name"] for idx in inspector.get_indexes("users")}
    if "ix_users_firebase_uid" not in indexes:
        op.create_index("ix_users_firebase_uid", "users", ["firebase_uid"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    indexes = {idx["name"] for idx in inspector.get_indexes("users")}
    if "ix_users_firebase_uid" in indexes:
        op.drop_index("ix_users_firebase_uid", table_name="users")
    cols = {col["name"] for col in inspector.get_columns("users")}
    if "firebase_uid" in cols:
        op.drop_column("users", "firebase_uid")
