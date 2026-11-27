"""Add Google Sign-In fields to users table and make password_hash nullable.

Revision ID: 0006_add_google_auth_fields
Revises: 0005_add_users_and_ownership
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0006_add_google_auth_fields"
down_revision = "0005_add_users_and_ownership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("users")}
    indexes = {i["name"] for i in inspector.get_indexes("users")}

    with op.batch_alter_table("users") as batch_op:
        if "password_hash" in cols:
            batch_op.alter_column(
                "password_hash",
                existing_type=sa.String(255),
                nullable=True,
            )
        if "auth_provider" not in cols:
            batch_op.add_column(
                sa.Column(
                    "auth_provider",
                    sa.String(30),
                    nullable=False,
                    server_default="email",
                )
            )
        if "google_sub" not in cols:
            batch_op.add_column(sa.Column("google_sub", sa.String(255), nullable=True))
        if "avatar_url" not in cols:
            batch_op.add_column(sa.Column("avatar_url", sa.String(500), nullable=True))
        if "ix_users_google_sub" not in indexes:
            batch_op.create_index("ix_users_google_sub", ["google_sub"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_google_sub")
        batch_op.drop_column("avatar_url")
        batch_op.drop_column("google_sub")
        batch_op.drop_column("auth_provider")
        batch_op.alter_column(
            "password_hash",
            existing_type=sa.String(255),
            nullable=False,
        )
