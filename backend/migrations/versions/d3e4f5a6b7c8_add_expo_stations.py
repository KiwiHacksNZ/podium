"""add expo stations and judge routes

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
"""

from alembic import op
import sqlalchemy as sa


revision = "d3e4f5a6b7c8"
down_revision = "c2d3e4f5a6b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("station", sa.Integer(), nullable=True))
    op.add_column(
        "event_judges", sa.Column("route_group", sa.String(length=1), nullable=True)
    )
    op.add_column("event_judges", sa.Column("start_station", sa.Integer(), nullable=True))
    op.add_column(
        "event_judges",
        sa.Column(
            "route_reverse", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    op.drop_column("event_judges", "route_reverse")
    op.drop_column("event_judges", "start_station")
    op.drop_column("event_judges", "route_group")
    op.drop_column("projects", "station")
