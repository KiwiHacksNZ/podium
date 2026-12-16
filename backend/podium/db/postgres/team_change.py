from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime
from sqlmodel import Field, SQLModel


class TeamChange(SQLModel, table=True):
    """Organiser edits. Keep the history even if a project is later deleted."""

    __tablename__ = "team_changes"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    event_id: UUID = Field(foreign_key="events.id", ondelete="CASCADE", index=True)
    project_id: UUID
    project_name: str
    actor_id: UUID
    actor_name: str
    member_id: UUID
    member_name: str
    action: str
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True)
    )
