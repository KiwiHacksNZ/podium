"""
Event model and API schemas.

An Event is a hackathon where users submit projects and vote.
"""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from pydantic import computed_field, field_validator
from sqlmodel import Field, SQLModel, Relationship

from podium.constants import EventPhase, MAX_RANK, RepoValidation, DemoValidation
from podium.db.postgres.links import EventAttendeeLink, EventJudgeLink

if TYPE_CHECKING:
    from podium.db.postgres.user import User
    from podium.db.postgres.project import Project
    from podium.db.postgres.vote import Vote
    from podium.db.postgres.referral import Referral
    from podium.db.postgres.judge_score import JudgeScore


class Event(SQLModel, table=True):
    """Hackathon event — maps to 'events' table."""

    __tablename__: str = "events"

    id: UUID = Field(default_factory=uuid4, primary_key=True)

    name: str = Field(max_length=255)
    slug: str = Field(max_length=50, unique=True, index=True)
    description: str = Field(default="")
    # The hackathon's theme/prompt — shown to attendees and to judges scoring "theme".
    theme: str = Field(default="")

    # Lifecycle phase — controls visibility, submissions, and the leaderboard.
    # The two judging/voting rounds are switched independently (see below).
    phase: str = Field(default=EventPhase.DRAFT, max_length=20)

    # The two rounds, opened and closed independently of each other: judges can
    # still be scoring while attendees vote, or either can run alone.
    judging_open: bool = Field(default=False)
    voting_open: bool = Field(default=False)

    # Submission settings
    demo_links_optional: bool = Field(default=False)

    # Validation config — controls background validation per field
    repo_validation: str = Field(default=RepoValidation.GITHUB, max_length=20)
    demo_validation: str = Field(default=DemoValidation.NONE, max_length=20)
    # Names an entry in validators/custom/REGISTRY; only relevant when
    # repo_validation or demo_validation is set to "custom".
    custom_validator: str | None = Field(default=None, max_length=50)

    # 6-digit code an organizer hands out so judges can claim access to THIS
    # event. NULL until generated. Secret — only ever exposed on EventPrivate.
    judge_code: str | None = Field(default=None, max_length=6, unique=True, index=True)

    # Comma-separated feature flags (e.g. "flagship,sleepover")
    feature_flags_csv: str = Field(default="", max_length=500)

    owner_id: UUID = Field(foreign_key="users.id")

    # PII policy — require attendees to have YSWS PII (address + DOB) before submitting
    require_ysws_pii: bool = Field(default=False)

    # AI policy — require projects to declare how AI was used and whether AI
    # wrote less than AI_CODE_LIMIT_PERCENT of the code
    require_ai_declaration: bool = Field(default=False)

    # Things teams must tick off before submitting, one per line. Empty = no checklist.
    checklist: str = Field(default="")
    # Most people allowed on a team, owner included. NULL = no limit.
    max_team_size: int | None = Field(default=None)

    # Set by the organizer once the event is over: moves it off the main event
    # lists and onto the public past-events archive.
    is_past: bool = Field(default=False)

    # Soft-delete — NULL means active; set to a timestamp to hide the event.
    deleted_at: datetime | None = Field(default=None)

    # Relationships
    owner: "User" = Relationship(back_populates="owned_events")
    attendees: list["User"] = Relationship(
        back_populates="events_attending", link_model=EventAttendeeLink
    )
    judges: list["User"] = Relationship(
        back_populates="events_judging", link_model=EventJudgeLink
    )
    projects: list["Project"] = Relationship(back_populates="event")
    votes: list["Vote"] = Relationship(back_populates="event")
    referrals: list["Referral"] = Relationship(back_populates="event")
    judge_scores: list["JudgeScore"] = Relationship(back_populates="event")

    @field_validator("phase")
    @classmethod
    def validate_phase(cls, v: str) -> str:
        valid = {p.value for p in EventPhase}
        if v not in valid:
            raise ValueError(f"phase must be one of {valid}")
        return v

    @field_validator("repo_validation")
    @classmethod
    def validate_repo_validation(cls, v: str) -> str:
        valid = {r.value for r in RepoValidation}
        if v not in valid:
            raise ValueError(f"repo_validation must be one of {valid}")
        return v

    @field_validator("demo_validation")
    @classmethod
    def validate_demo_validation(cls, v: str) -> str:
        valid = {d.value for d in DemoValidation}
        if v not in valid:
            raise ValueError(f"demo_validation must be one of {valid}")
        return v

    @computed_field
    @property
    def feature_flags_list(self) -> list[str]:
        if not self.feature_flags_csv:
            return []
        return [f.strip() for f in self.feature_flags_csv.split(",") if f.strip()]

    @computed_field
    @property
    def finalist_count(self) -> int:
        """How many projects have been locked in as finalists (0 before judging ends)."""
        return sum(1 for p in (self.projects or []) if p.is_finalist)

    @computed_field
    @property
    def max_votes_per_user(self) -> int:
        """Ballot size: every attendee ranks up to MAX_RANK projects."""
        return MAX_RANK

    @property
    def projects_locked(self) -> bool:
        """Submitted projects can't change once judging has started, so every judge
        scores the same thing. Either signal counts: rounds and phase move
        independently. Drafts aren't covered, which is how latecomers get in."""
        return self.judging_open or self.phase in {
            EventPhase.JUDGING,
            EventPhase.VOTING,
            EventPhase.CLOSED,
        }

    @computed_field
    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


# =============================================================================
# API SCHEMAS
# =============================================================================


class EventPublic(SQLModel):
    """Public event info — visible to anyone."""

    id: UUID
    name: str
    slug: str
    description: str
    theme: str = ""
    phase: str
    demo_links_optional: bool
    require_ysws_pii: bool
    require_ai_declaration: bool
    judging_open: bool
    voting_open: bool
    is_past: bool
    max_votes_per_user: int
    finalist_count: int
    # Expose validation config so the frontend can drive instant warnings
    repo_validation: str
    demo_validation: str
    checklist: str = ""
    max_team_size: int | None = None


class EventPrivate(EventPublic):
    """Extended event info — visible to owner and superadmins."""

    owner_id: UUID
    custom_validator: str | None
    judge_code: str | None = None
    feature_flags_csv: str
    deleted_at: datetime | None = None


class EventUpdate(SQLModel):
    """Request body for updating an event (PATCH semantics — all fields optional)."""

    name: str | None = None
    description: str | None = None
    theme: str | None = None
    phase: str | None = None
    judging_open: bool | None = None
    voting_open: bool | None = None
    is_past: bool | None = None
    demo_links_optional: bool | None = None
    require_ysws_pii: bool | None = None
    require_ai_declaration: bool | None = None
    checklist: str | None = Field(default=None, max_length=2000)
    max_team_size: int | None = Field(default=None, ge=1, le=100)
    repo_validation: str | None = None
    demo_validation: str | None = None
    custom_validator: str | None = None
    feature_flags_csv: str | None = None
