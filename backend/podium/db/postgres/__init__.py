"""
PostgreSQL models and database utilities.

This module exports all SQLModel table models and database utilities.
Import from here to get everything you need:

    from podium.db.postgres import User, Event, Project, get_session

Query patterns:
    # PK lookup (preferred for single ID)
    user = await session.get(User, user_id)

    # Field lookup (use typed helpers)
    user = await scalar_one_or_none(session, select(User).where(User.email == email))
    projects = await scalar_all(session, select(Project).where(Project.event_id == eid))
"""

from podium.db.postgres.base import async_session_factory, get_session, get_ro_session, engine, init_db, scalar_one_or_none, scalar_all
from podium.db.postgres.judge_code import JudgeCode
from podium.db.postgres.links import EventAttendeeLink, EventJudgeLink, ProjectCollaboratorLink
from podium.db.postgres.user import User, UserPublic, UserPrivate, UserInternal, UserSignup, UserUpdate, user_to_private, default_display_name
from podium.db.postgres.event import Event, EventPublic, EventPrivate, EventUpdate
from podium.db.postgres.project import (
    Project,
    ProjectPublic,
    ProjectPrivate,
    ProjectCreate,
    ProjectUpdate,
)
from podium.db.postgres.vote import Vote
from podium.db.postgres.series import EventSeries, EventSeriesPublic, EventSeriesCreate
from podium.db.postgres.judge_score import (
    JudgeScore,
    JudgeScorePublic,
    JudgeScoreUpsert,
)
from podium.db.postgres.team_change import TeamChange
from podium.db.postgres.vote_audit import VoteAuditLog
from podium.db.postgres.referral import Referral
from podium.db.postgres.magic_link import MagicLink

__all__ = [
    # Database utilities
    "async_session_factory",
    "get_session",
    "get_ro_session",
    "engine",
    "init_db",
    "scalar_one_or_none",
    "scalar_all",
    # Link tables (many-to-many)
    "EventAttendeeLink",
    "EventJudgeLink",
    "JudgeCode",
    "ProjectCollaboratorLink",
    # User
    "User",
    "UserPublic",
    "UserPrivate",
    "UserInternal",
    "UserSignup",
    "UserUpdate",
    "user_to_private",
    "default_display_name",
    # Event
    "Event",
    "EventPublic",
    "EventPrivate",
    "EventUpdate",
    # Project
    "Project",
    "ProjectPublic",
    "ProjectPrivate",
    "ProjectCreate",
    "ProjectUpdate",
    # Series
    "EventSeries",
    "EventSeriesPublic",
    "EventSeriesCreate",
    # Vote & Referral
    "Vote",
    "VoteAuditLog",
    "TeamChange",
    # Judging
    "JudgeScore",
    "JudgeScorePublic",
    "JudgeScoreUpsert",
    "Referral",
    "MagicLink",
]
