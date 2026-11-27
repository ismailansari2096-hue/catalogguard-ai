"""Initial v1 baseline schema (safe for existing v1 SQLite databases).

Revision ID: 0001_initial_v1_baseline
Revises:
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0001_initial_v1_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())

    if "products" not in existing:
        op.create_table(
            "products",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("sku", sa.String(100), nullable=False, unique=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("category", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("brand", sa.String(120), nullable=True),
            sa.Column("color", sa.String(80), nullable=True),
            sa.Column("material", sa.String(120), nullable=True),
            sa.Column("dimensions", sa.String(120), nullable=True),
            sa.Column("weight", sa.String(80), nullable=True),
            sa.Column("extra_attributes", sa.JSON(), nullable=False),
            sa.Column("master_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("master_confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_products_sku", "products", ["sku"], unique=True)
        op.create_index("ix_products_category", "products", ["category"])

    if "evidence" not in existing:
        op.create_table(
            "evidence",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
            sa.Column("evidence_type", sa.String(50), nullable=False),
            sa.Column("original_filename", sa.String(255), nullable=False),
            sa.Column("stored_filename", sa.String(255), nullable=False, unique=True),
            sa.Column("mime_type", sa.String(100), nullable=False),
            sa.Column("file_size_bytes", sa.Integer(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("ai_extraction_status", sa.String(40), nullable=False, server_default="pending"),
            sa.Column("ai_extracted_json", sa.JSON(), nullable=True),
            sa.Column("ai_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_evidence_product_id", "evidence", ["product_id"])

    if "product_attributes" not in existing:
        op.create_table(
            "product_attributes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
            sa.Column("attribute_name", sa.String(100), nullable=False),
            sa.Column("value", sa.Text(), nullable=False),
            sa.Column("source", sa.String(40), nullable=False, server_default="manual"),
            sa.Column("confidence", sa.Float(), nullable=True),
            sa.Column("evidence_id", sa.Integer(), sa.ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True),
            sa.Column("is_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_product_attributes_product_id", "product_attributes", ["product_id"])
        op.create_index("ix_product_attributes_attribute_name", "product_attributes", ["attribute_name"])

    if "listing_audits" not in existing:
        op.create_table(
            "listing_audits",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("marketplace_template", sa.String(60), nullable=False),
            sa.Column("original_filename", sa.String(255), nullable=False),
            sa.Column("stored_csv_path", sa.String(255), nullable=False),
            sa.Column("total_rows", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("matched_products", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("issues_found", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("missing_fields_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("conflicts_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("equivalent_terms_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("unsupported_claims_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(40), nullable=False, server_default="completed"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "audit_issues" not in existing:
        op.create_table(
            "audit_issues",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("audit_id", sa.Integer(), sa.ForeignKey("listing_audits.id", ondelete="CASCADE"), nullable=False),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
            sa.Column("row_index", sa.Integer(), nullable=False),
            sa.Column("sku", sa.String(100), nullable=False),
            sa.Column("marketplace_name", sa.String(100), nullable=False),
            sa.Column("attribute_name", sa.String(100), nullable=False),
            sa.Column("marketplace_value", sa.Text(), nullable=True),
            sa.Column("master_value", sa.Text(), nullable=True),
            sa.Column("supporting_evidence", sa.Text(), nullable=True),
            sa.Column("issue_type", sa.String(50), nullable=False),
            sa.Column("severity", sa.String(20), nullable=False, server_default="medium"),
            sa.Column("recommended_correction", sa.Text(), nullable=True),
            sa.Column("explanation", sa.Text(), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=True),
            sa.Column("review_status", sa.String(30), nullable=False, server_default="pending"),
            sa.Column("previous_value", sa.Text(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reviewer_note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_audit_issues_audit_id", "audit_issues", ["audit_id"])
        op.create_index("ix_audit_issues_product_id", "audit_issues", ["product_id"])
        op.create_index("ix_audit_issues_sku", "audit_issues", ["sku"])
        op.create_index("ix_audit_issues_issue_type", "audit_issues", ["issue_type"])
        op.create_index("ix_audit_issues_review_status", "audit_issues", ["review_status"])

    if "approval_history" not in existing:
        op.create_table(
            "approval_history",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("issue_id", sa.Integer(), sa.ForeignKey("audit_issues.id", ondelete="CASCADE"), nullable=False),
            sa.Column("audit_id", sa.Integer(), sa.ForeignKey("listing_audits.id", ondelete="CASCADE"), nullable=False),
            sa.Column("action", sa.String(20), nullable=False),
            sa.Column("previous_value", sa.Text(), nullable=True),
            sa.Column("new_value", sa.Text(), nullable=True),
            sa.Column("reviewer_note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_approval_history_issue_id", "approval_history", ["issue_id"])
        op.create_index("ix_approval_history_audit_id", "approval_history", ["audit_id"])

    if "activity_logs" not in existing:
        op.create_table(
            "activity_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("entity_type", sa.String(50), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=True),
            sa.Column("action", sa.String(80), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    # Baseline v1 tables are preserved by default on downgrade of 0002;
    # full teardown only if explicitly downgrading past 0001.
    for tbl in [
        "activity_logs",
        "approval_history",
        "audit_issues",
        "listing_audits",
        "product_attributes",
        "evidence",
        "products",
    ]:
        op.drop_table(tbl)
