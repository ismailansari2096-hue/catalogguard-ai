"""Add metadata_json column to agent_findings for structured visual references.

Revision ID: 0004_agent_finding_metadata
Revises: 0003_approval_history_finding_id
Create Date: 2026-11-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_agent_finding_metadata"
down_revision = "0003_approval_history_finding_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("agent_findings") as batch_op:
        batch_op.add_column(sa.Column("metadata_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agent_findings") as batch_op:
        batch_op.drop_column("metadata_json")
