"""add submission checklist and team limit to events

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
"""

from alembic import op
import sqlalchemy as sa


revision = "e4f5a6b7c8d9"
down_revision = "d3e4f5a6b7c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "events",
        sa.Column("checklist", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column("events", sa.Column("max_team_size", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("events", "max_team_size")
    op.drop_column("events", "checklist")
