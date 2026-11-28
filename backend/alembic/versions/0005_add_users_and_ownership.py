"""Add users table, owner_id columns, and per-owner SKU uniqueness.

Revision ID: 0005_add_users_and_ownership
Revises: 0004_agent_finding_metadata
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0005_add_users_and_ownership"
down_revision = "0004_agent_finding_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())

    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False, unique=True),
            sa.Column("full_name", sa.String(150), nullable=False),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    # Products: add owner_id and scope SKU uniqueness to (owner_id, sku)
    existing_indexes = {idx["name"]: idx for idx in inspector.get_indexes("products")}
    existing_uqs = inspector.get_unique_constraints("products")
    uq_names = {uq.get("name") for uq in existing_uqs if uq.get("name")}
    naming = {"uq": "uq_%(table_name)s_%(column_0_name)s"}
    recreate_mode = "always" if bind.dialect.name == "sqlite" else "auto"

    with op.batch_alter_table("products", recreate=recreate_mode, naming_convention=naming) as batch_op:
        for idx_name, idx_info in existing_indexes.items():
            if (
                idx_info.get("column_names") == ["sku"]
                and idx_name
                and idx_name not in uq_names
                and not idx_name.startswith("sqlite_autoindex_")
            ):
                batch_op.drop_index(idx_name)
        for uq in existing_uqs:
            if uq.get("column_names") == ["sku"]:
                uq_name = uq.get("name") or "uq_products_sku"
                batch_op.drop_constraint(uq_name, type_="unique")
        if bind.dialect.name == "sqlite" and not any(uq.get("column_names") == ["sku"] for uq in existing_uqs):
            # Inline UNIQUE(sku) in legacy SQLite schemas may be reflected as uq_products_sku via naming_convention
            for idx_info in existing_indexes.values():
                if idx_info.get("column_names") == ["sku"] and idx_info.get("unique") and (idx_info.get("name") or "").startswith("sqlite_autoindex_"):
                    batch_op.drop_constraint("uq_products_sku", type_="unique")
                    break

        batch_op.add_column(sa.Column("owner_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_products_owner_id", "users", ["owner_id"], ["id"], ondelete="CASCADE"
        )
        batch_op.create_index("ix_products_owner_id", ["owner_id"])
        batch_op.create_index("ix_products_sku", ["sku"], unique=False)
        batch_op.create_unique_constraint("uq_products_owner_sku", ["owner_id", "sku"])

    for tbl in ("listing_audits", "activity_logs", "agent_runs"):
        with op.batch_alter_table(tbl) as batch_op:
            batch_op.add_column(sa.Column("owner_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                f"fk_{tbl}_owner_id", "users", ["owner_id"], ["id"], ondelete="CASCADE"
            )
            batch_op.create_index(f"ix_{tbl}_owner_id", ["owner_id"])


def downgrade() -> None:
    for tbl in ("agent_runs", "activity_logs", "listing_audits"):
        with op.batch_alter_table(tbl) as batch_op:
            batch_op.drop_index(f"ix_{tbl}_owner_id")
            batch_op.drop_constraint(f"fk_{tbl}_owner_id", type_="foreignkey")
            batch_op.drop_column("owner_id")

    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_constraint("uq_products_owner_sku", type_="unique")
        batch_op.drop_index("ix_products_sku")
        batch_op.drop_index("ix_products_owner_id")
        batch_op.drop_constraint("fk_products_owner_id", type_="foreignkey")
        batch_op.drop_column("owner_id")
        batch_op.create_index("ix_products_sku", ["sku"], unique=True)

    op.drop_table("users")
