"""
Project model and API schemas.

A Project is a hackathon submission that belongs to an Event.
"""

from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from pydantic import computed_field
from sqlmodel import Field, SQLModel, Relationship

from podium.constants import RANK_POINTS, ValidationStatus
from podium.db.postgres.links import ProjectCollaboratorLink

if TYPE_CHECKING:
    from podium.db.postgres.user import User
    from podium.db.postgres.event import Event
    from podium.db.postgres.vote import Vote
    from podium.db.postgres.judge_score import JudgeScore



class Project(SQLModel, table=True):
    """Hackathon project submission - maps to 'projects' table."""

    __tablename__: str = "projects"

    # Primary key - auto-generated UUID
    id: UUID = Field(default_factory=uuid4, primary_key=True)

    # Core fields
    name: str = Field(max_length=255)
    team_name: str = Field(default="", max_length=100)
    repo: str = Field(default="")  # TEXT - URLs can be long
    image_url: str = Field(default="")  # TEXT - URLs with tokens can be very long
    demo: str = Field(default="")  # TEXT - URLs can be long
    description: str = Field(default="")
    join_code: str = Field(max_length=20, unique=True)
    hours_spent: int = Field(default=0)

    # AI declaration — required when the event sets require_ai_declaration.
    # ai_under_limit: did AI write less than AI_CODE_LIMIT_PERCENT of the code?
    ai_declaration: str = Field(default="", max_length=1000)
    ai_under_limit: bool | None = Field(default=None)

    # Background validation result — updated asynchronously after project save
    validation_status: str = Field(default=ValidationStatus.PENDING, max_length=20)
    validation_message: str = Field(default="")

    # Set when an organizer locks in the top finalists after judging. Only
    # finalists appear on the attendee ballot.
    is_finalist: bool = Field(default=False)

    # Drafts let a team form (via join code) before the project is ready. They
    # stay out of the showcase, judging, and voting until the owner ships them.
    is_draft: bool = Field(default=False)

    # Table number at the expo. NULL until the organizer assigns stations.
    station: int | None = Field(default=None)

    # Computed field pattern: use @computed_field for derived values.
    # Requires eager-loading the relationship: select(Project).options(selectinload(Project.votes))
    @computed_field  # type: ignore[prop-decorator]
    @property
    def points(self) -> int:
        """Weighted ballot score — 3 for a 1st choice, 2 for a 2nd, 1 for a 3rd."""
        return sum(RANK_POINTS.get(v.rank, 0) for v in (self.votes or []))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def rank_counts(self) -> list[int]:
        """How many ballots placed this project 1st, 2nd, 3rd — explains `points`,
        since a project with fewer but higher-ranked votes can outscore one with more."""
        counts = [0] * len(RANK_POINTS)
        for v in self.votes or []:
            if v.rank in RANK_POINTS:
                counts[v.rank - 1] += 1
        return counts

    @property
    def leaderboard_key(self) -> tuple[int, ...]:
        """Sort key: points, then most 1st choices, then most 2nd choices, ..."""
        return (self.points, *self.rank_counts)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def judge_score(self) -> float:
        """Mean judge total out of 40 — requires selectinload(Project.judge_scores)."""
        scores = self.judge_scores or []
        if not scores:
            return 0.0
        return round(sum(s.total for s in scores) / len(scores), 2)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def judge_count(self) -> int:
        """How many judges have scored this project."""
        return len(self.judge_scores or [])

    @computed_field
    @property
    def owner_display_name(self) -> str:
        """Owner's display name — requires selectinload(Project.owner)."""
        if not self.owner:
            return ""
        return self.owner.display_name

    @computed_field
    @property
    def collaborator_display_names(self) -> list[str]:
        """Collaborator display names — requires selectinload(Project.collaborators)."""
        return [c.display_name for c in (self.collaborators or [])]

    @computed_field
    @property
    def collaborator_ids(self) -> list[UUID]:
        """Collaborator IDs — requires selectinload(Project.collaborators)."""
        return [c.id for c in (self.collaborators or [])]

    # Foreign keys
    owner_id: UUID = Field(foreign_key="users.id")
    event_id: UUID = Field(foreign_key="events.id")

    # Relationships
    owner: "User" = Relationship(back_populates="owned_projects")
    event: "Event" = Relationship(back_populates="projects")
    collaborators: list["User"] = Relationship(
        back_populates="projects_collaborating", link_model=ProjectCollaboratorLink
    )
    votes: list["Vote"] = Relationship(back_populates="project")
    judge_scores: list["JudgeScore"] = Relationship(back_populates="project")



# =============================================================================
# API SCHEMAS
# =============================================================================


class ProjectPublic(SQLModel):
    """Public project info - visible to anyone."""

    id: UUID
    name: str
    team_name: str = ""
    repo: str
    image_url: str
    demo: str
    description: str
    points: int
    rank_counts: list[int] = []
    ai_declaration: str = ""
    ai_under_limit: bool | None = None
    is_finalist: bool = False
    # Set on the closed-event leaderboard only: the judges' top-scored project
    judges_pick: bool = False
    station: int | None = None
    owner_id: UUID
    owner_display_name: str = ""
    collaborator_display_names: list[str] = []


class ProjectPrivate(ProjectPublic):
    """Private project info - visible to owner and collaborators."""

    join_code: str
    is_draft: bool = False
    collaborator_ids: list[UUID] = []
    hours_spent: int
    event_id: UUID
    # Filled in by /projects/mine so the page can link every project's event,
    # including events the user no longer attends
    event_name: str = ""
    event_slug: str = ""
    # Also filled in by /projects/mine: submitted, and judging has started
    is_locked: bool = False
    validation_status: str
    validation_message: str


class ProjectCreate(SQLModel):
    """Request body for creating a project."""

    name: str
    team_name: str = Field(default="", max_length=100)
    repo: str = ""
    image_url: str = ""
    demo: str = ""
    description: str = ""
    hours_spent: int = 0
    ai_declaration: str = Field(default="", max_length=1000)
    ai_under_limit: bool | None = None
    event_id: UUID
    is_draft: bool = False
    # The team ticked off the event's checklist. Checked on submit, not stored.
    checklist_confirmed: bool = False


class ProjectUpdate(SQLModel):
    """Request body for updating a project. All fields optional."""

    name: str | None = None
    team_name: str | None = Field(default=None, max_length=100)
    repo: str | None = None
    image_url: str | None = None
    demo: str | None = None
    description: str | None = None
    hours_spent: int | None = None
    ai_declaration: str | None = Field(default=None, max_length=1000)
    ai_under_limit: bool | None = None
    # Only False is honoured: a shipped project can't go back to being a draft.
    is_draft: bool | None = None
    # See ProjectCreate. Only needed when shipping a draft.
    checklist_confirmed: bool | None = None
