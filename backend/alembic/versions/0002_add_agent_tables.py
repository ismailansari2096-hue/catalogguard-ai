"""Add agent_runs, agent_step_logs, and agent_findings tables.

Revision ID: 0002_add_agent_tables
Revises: 0001_initial_v1_baseline
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_add_agent_tables"
down_revision = "0001_initial_v1_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("audit_id", sa.Integer(), sa.ForeignKey("listing_audits.id", ondelete="SET NULL"), nullable=True),
        sa.Column("workflow_type", sa.String(60), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="queued"),
        sa.Column("idempotency_key", sa.String(120), nullable=True, unique=True),
        sa.Column("overall_risk_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_runs_product_id", "agent_runs", ["product_id"])
    op.create_index("ix_agent_runs_audit_id", "agent_runs", ["audit_id"])
    op.create_index("ix_agent_runs_workflow_type", "agent_runs", ["workflow_type"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])
    op.create_index("ix_agent_runs_idempotency_key", "agent_runs", ["idempotency_key"], unique=True)

    op.create_table(
        "agent_step_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_step_logs_run_id", "agent_step_logs", ["run_id"])

    op.create_table(
        "agent_findings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("audit_issue_id", sa.Integer(), sa.ForeignKey("audit_issues.id", ondelete="SET NULL"), nullable=True),
        sa.Column("evidence_id", sa.Integer(), sa.ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agent_name", sa.String(80), nullable=False),
        sa.Column("finding_type", sa.String(60), nullable=False),
        sa.Column("attribute_name", sa.String(100), nullable=False),
        sa.Column("current_value", sa.Text(), nullable=True),
        sa.Column("recommended_correction", sa.Text(), nullable=True),
        sa.Column("risk_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("review_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_findings_run_id", "agent_findings", ["run_id"])
    op.create_index("ix_agent_findings_product_id", "agent_findings", ["product_id"])
    op.create_index("ix_agent_findings_audit_issue_id", "agent_findings", ["audit_issue_id"])
    op.create_index("ix_agent_findings_evidence_id", "agent_findings", ["evidence_id"])
    op.create_index("ix_agent_findings_finding_type", "agent_findings", ["finding_type"])
    op.create_index("ix_agent_findings_review_status", "agent_findings", ["review_status"])


def downgrade() -> None:
    op.drop_table("agent_findings")
    op.drop_table("agent_step_logs")
    op.drop_table("agent_runs")
