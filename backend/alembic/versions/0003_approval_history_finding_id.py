"""Add finding_id to approval_history and allow nullable issue_id/audit_id.

Revision ID: 0003_approval_history_finding_id
Revises: 0002_add_agent_tables
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_approval_history_finding_id"
down_revision = "0002_add_agent_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("approval_history") as batch_op:
        batch_op.alter_column("issue_id", existing_type=sa.Integer(), nullable=True)
        batch_op.alter_column("audit_id", existing_type=sa.Integer(), nullable=True)
        batch_op.add_column(sa.Column("finding_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_approval_history_finding_id",
            "agent_findings",
            ["finding_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_index("ix_approval_history_finding_id", ["finding_id"])


def downgrade() -> None:
    with op.batch_alter_table("approval_history") as batch_op:
        batch_op.drop_index("ix_approval_history_finding_id")
        batch_op.drop_constraint("fk_approval_history_finding_id", type_="foreignkey")
        batch_op.drop_column("finding_id")
        batch_op.alter_column("audit_id", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("issue_id", existing_type=sa.Integer(), nullable=False)
