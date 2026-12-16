"""ai audit log

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16 11:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("document_name", sa.String(length=255), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("ai_events", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_ai_events_project_id"), ["project_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("ai_events", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_ai_events_project_id"))
    op.drop_table("ai_events")
