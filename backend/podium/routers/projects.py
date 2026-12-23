import io
import logging
import os
import warnings
from secrets import token_urlsafe
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, HTTPException, Path as FastAPIPath, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError
from sqlalchemy import func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy.orm import selectinload

from podium.db.postgres import (
    User,
    Event,
    Project,
    ProjectPublic,
    ProjectPrivate,
    ProjectCreate,
    ProjectUpdate,
    Vote,
    VoteAuditLog,
    get_session,
    get_ro_session,
    scalar_one_or_none,
    scalar_all,
)
from podium.db.postgres.base import async_session_factory
from podium.authz import has_admin_permission
from podium.routers.auth import get_current_user
from podium.limiter import limiter
from podium.cache import cache_delete
from podium.teams import add_teammate, attendance_blocker
from podium.stations import seat_late_project
from podium.urls import public_url
from podium.validators import itch, repo as repo_validator, CUSTOM_VALIDATORS
from podium.validators.base import ValidationResult
from podium.constants import (
    AI_CODE_LIMIT_PERCENT,
    BAD_AUTH,
    BAD_ACCESS,
    RepoValidation,
    DemoValidation,
    ValidationStatus,
    PlatformAdminPermission,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects", tags=["projects"])

PROJECT_IMAGE_DIR = Path(os.getenv("PODIUM_UPLOADS_DIR", "./uploads")) / "project-images"
MAX_PROJECT_IMAGE_BYTES = 8 * 1024 * 1024
# These are card thumbnails, never viewed full-bleed, but they are served off the
# VPS by uvicorn — so a showcase page of 40 unresized phone photos is hundreds of
# megabytes out the door every time someone opens it, multiplied by everyone in
# the room. Downscaling on upload is what keeps that survivable.
MAX_PROJECT_IMAGE_DIMENSION = 1200
JPEG_QUALITY = 82
WEBP_QUALITY = 82
ALLOWED_IMAGE_CONTENT_TYPES = {"image/gif", "image/jpeg", "image/png", "image/webp"}
IMAGE_FORMAT_EXTENSIONS = {
    "GIF": {".gif"},
    "JPEG": {".jpeg", ".jpg"},
    "PNG": {".png"},
    "WEBP": {".webp"},
}


PROJECT_LOCKED = HTTPException(
    status_code=403,
    detail="Judging has started, so submitted projects can't be changed",
)


def needs_validation(project: Project) -> bool:
    """Drafts are only checked for their repo, and not at all without one."""
    return not project.is_draft or bool(project.repo)


def validate_demo_field(demo: str | None, event: Event) -> None:
    """Raise 422 if demo is required but missing."""
    if not event.demo_links_optional and not (demo and demo.strip()):
        raise HTTPException(status_code=422, detail="Demo URL is required for this event")


def validate_checklist(confirmed: bool | None, event: Event) -> None:
    """Raise 422 if the event has a checklist and the team hasn't confirmed it."""
    if event.checklist.strip() and not confirmed:
        raise HTTPException(
            status_code=422, detail="Tick off the event's checklist before submitting"
        )


def validate_ai_declaration(
    declaration: str | None, under_limit: bool | None, event: Event
) -> None:
    """Raise 422 if the event requires an AI declaration and it's incomplete."""
    if not event.require_ai_declaration:
        return
    if not (declaration and declaration.strip()):
        raise HTTPException(
            status_code=422,
            detail="Describe how you used AI (write 'None' if you didn't use any)",
        )
    if under_limit is None:
        raise HTTPException(
            status_code=422,
            detail=f"Say whether AI wrote less than {AI_CODE_LIMIT_PERCENT}% of your code",
        )


def _downscale_project_image(destination: Path, image_format: str) -> None:
    """Shrink an uploaded image in place so the showcase page stays cheap to load.

    Runs after the file has been validated, and is best-effort: if anything goes
    wrong the validated original is left untouched rather than failing someone's
    submission over a thumbnail.

    Re-encoding also drops EXIF, which is worth having on its own — phone photos
    carry GPS coordinates, and these images are public.
    """
    try:
        with Image.open(destination) as image:
            animated = getattr(image, "n_frames", 1) > 1
            if not animated:
                # Phone cameras record rotation in EXIF rather than pixels, so
                # without this a portrait photo re-encodes sideways. Only safe on
                # stills: on an animated image it collapses every frame into one.
                image = ImageOps.exif_transpose(image)

            if max(image.size) <= MAX_PROJECT_IMAGE_DIMENSION:
                return

            frames = [_fit(frame.copy()) for frame in ImageSequence.Iterator(image)]
            durations = [
                frame.info.get("duration", 100)
                for frame in ImageSequence.Iterator(image)
            ]
            loop = image.info.get("loop", 0)

        save_options: dict = {}
        if image_format == "JPEG":
            save_options = {"quality": JPEG_QUALITY, "optimize": True, "progressive": True}
        elif image_format == "PNG":
            save_options = {"optimize": True}
        elif image_format == "WEBP":
            save_options = {"quality": WEBP_QUALITY, "method": 6}

        if len(frames) > 1:
            save_options |= {
                "save_all": True,
                "append_images": frames[1:],
                "loop": loop,
                "duration": durations,
            }

        encoded = io.BytesIO()
        frames[0].save(encoded, format=image_format, **save_options)

        # Fewer pixels does not guarantee fewer bytes — downscaling a photographic
        # PNG turns cleanly-compressible detail into per-pixel noise and can come
        # out bigger than the original. Bandwidth is the whole point, so keep
        # whichever is actually smaller.
        if encoded.tell() < destination.stat().st_size:
            destination.write_bytes(encoded.getvalue())
    except Exception:
        logger.warning("Could not downscale %s; keeping the original", destination.name)


def _fit(frame: Image.Image) -> Image.Image:
    frame.thumbnail(
        (MAX_PROJECT_IMAGE_DIMENSION, MAX_PROJECT_IMAGE_DIMENSION), Image.LANCZOS
    )
    return frame


async def _save_project_image(file: UploadFile) -> str:
    if file.content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise HTTPException(status_code=422, detail="Project image must be an image file")

    suffix = Path(file.filename or "").suffix.lower()
    if not any(suffix in extensions for extensions in IMAGE_FORMAT_EXTENSIONS.values()):
        raise HTTPException(status_code=422, detail="Unsupported image type")

    PROJECT_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4()}{suffix}"
    destination = PROJECT_IMAGE_DIR / filename

    total = 0
    try:
        with destination.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_PROJECT_IMAGE_BYTES:
                    raise HTTPException(status_code=413, detail="Project image must be 8MB or smaller")
                out.write(chunk)

        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(destination) as image:
                image.verify()
                image_format = image.format

        if not image_format or suffix not in IMAGE_FORMAT_EXTENSIONS.get(image_format, set()):
            raise HTTPException(status_code=422, detail="Image contents do not match its file type")

        # Pillow is CPU-bound and blocking; on the event loop a few concurrent
        # uploads would stall every other request this worker is serving.
        await run_in_threadpool(_downscale_project_image, destination, image_format)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="Invalid project image") from exc

    return filename


async def _run_background_validation(project_id: UUID) -> None:
    """Open a fresh DB session and run all validators for the project's event config.

    Updates project.validation_status and project.validation_message in-place.
    Runs after the response is sent so it never blocks the user.
    """
    if not async_session_factory:
        return

    async with async_session_factory() as session:
        project = await scalar_one_or_none(
            session,
            select(Project).where(Project.id == project_id).options(selectinload(Project.votes)),
        )
        if not project:
            return

        event = await session.get(Event, project.event_id)
        if not event:
            return

        messages: list[str] = []
        all_valid = True

        try:
            # ── repo validation ──────────────────────────────────────────────────
            if event.repo_validation == RepoValidation.GITHUB and project.repo:
                result = await repo_validator.validate(project.repo)
                if not result.valid:
                    all_valid = False
                    if result.message:
                        messages.append(result.message)
            elif event.repo_validation == RepoValidation.GIT and project.repo:
                result = await repo_validator.validate_git_url(project.repo)
                if not result.valid:
                    all_valid = False
                    if result.message:
                        messages.append(result.message)
            elif event.repo_validation == RepoValidation.CUSTOM and event.custom_validator:
                module = CUSTOM_VALIDATORS.get(event.custom_validator)
                if module and hasattr(module, "validate_repo"):
                    result = await module.validate_repo(project.repo)
                    if not result.valid:
                        all_valid = False
                        if result.message:
                            messages.append(result.message)

            # ── demo validation ──────────────────────────────────────────────────
            # Drafts only get the repo check: a team still building has no demo yet
            check_demo = not project.is_draft
            if check_demo and event.demo_validation == DemoValidation.ITCH and project.demo:
                result = await itch.validate(project.demo)
                if not result.valid:
                    all_valid = False
                    if result.message:
                        messages.append(result.message)
            elif check_demo and event.demo_validation == DemoValidation.CUSTOM and event.custom_validator:
                module = CUSTOM_VALIDATORS.get(event.custom_validator)
                if module and hasattr(module, "validate_demo"):
                    result = await module.validate_demo(project.demo)
                    if not result.valid:
                        all_valid = False
                        if result.message:
                            messages.append(result.message)
        except Exception as e:
            all_valid = False
            messages.append(f"Validation error: {e}")
        finally:
            project.validation_status = ValidationStatus.VALID if all_valid else ValidationStatus.WARNING
            project.validation_message = " | ".join(messages)
            await session.commit()


@router.get("/mine")
async def get_projects(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[ProjectPrivate]:
    """Get projects owned by or collaborated on by the current user."""
    stmt = (
        select(User)
        .where(User.id == user.id)
        .options(
            selectinload(User.owned_projects).options(
                selectinload(Project.votes),
                selectinload(Project.owner),
                selectinload(Project.collaborators),
                selectinload(Project.event),
            ),
            selectinload(User.projects_collaborating).options(
                selectinload(Project.votes),
                selectinload(Project.owner),
                selectinload(Project.collaborators),
                selectinload(Project.event),
            ),
        )
    )
    u = await scalar_one_or_none(session, stmt)
    if not u:
        raise BAD_AUTH
    all_projects = list(u.owned_projects) + list(u.projects_collaborating)
    return [
        ProjectPrivate.model_validate(p).model_copy(
            update={
                "event_name": p.event.name if p.event else "",
                "event_slug": p.event.slug if p.event else "",
                "is_locked": bool(p.event and p.event.projects_locked and not p.is_draft),
            }
        )
        for p in all_projects
    ]


@router.post("/")
async def create_project(
    project: ProjectCreate,
    background_tasks: BackgroundTasks,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Create a new project and schedule background validation."""
    stmt = (
        select(Event)
        .where(Event.id == project.event_id)
        .options(selectinload(Event.attendees))
    )
    event = await scalar_one_or_none(session, stmt)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    if not project.is_draft:
        validate_demo_field(project.demo, event)
        validate_ai_declaration(project.ai_declaration, project.ai_under_limit, event)
        validate_checklist(project.checklist_confirmed, event)

    if user not in event.attendees:
        raise HTTPException(status_code=403, detail="Owner not part of event")

    while True:
        join_code = token_urlsafe(3).upper()
        code_exists = await scalar_one_or_none(
            session, select(Project).where(func.upper(Project.join_code) == join_code)
        )
        if not code_exists:
            break

    new_project = Project.model_validate(
        project,
        update={
            "demo": project.demo or "",
            "description": project.description or "",
            "join_code": join_code,
            "owner_id": user.id,
        },
    )
    if not needs_validation(new_project):
        new_project.validation_status = ValidationStatus.VALID
    session.add(new_project)
    await seat_late_project(session, new_project)
    await session.commit()
    await session.refresh(new_project)

    if needs_validation(new_project):
        background_tasks.add_task(_run_background_validation, new_project.id)
    return {"id": str(new_project.id), "join_code": new_project.join_code}


@router.post("/join")
async def join_project(
    join_code: Annotated[str, Query(description="Project join code")],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Join a project as a collaborator."""
    stmt = (
        select(Project)
        .where(func.upper(Project.join_code) == join_code.upper())
        .options(selectinload(Project.collaborators))
        # Two people joining at once mustn't both take the last place
        .with_for_update()
    )
    project = await scalar_one_or_none(session, stmt)
    if not project:
        raise HTTPException(status_code=404, detail="No project found")

    stmt = (
        select(Event)
        .where(Event.id == project.event_id)
        .options(selectinload(Event.attendees))
    )
    event = await scalar_one_or_none(session, stmt)
    if not event:
        raise BAD_ACCESS
    # An invite link is enough to take part: someone who hasn't pressed "Join
    # this event" yet is added to it, under the same rule as that button.
    needs_attending = user not in event.attendees
    if needs_attending and await attendance_blocker(session, event):
        raise BAD_ACCESS
    if event.projects_locked and not project.is_draft:
        raise HTTPException(
            status_code=403,
            detail="Judging has started, so this team can't take new members",
        )
    await add_teammate(session, event, project, user)
    if needs_attending:
        # After the team checks, so a full team never leaves a stray attendee
        event.attendees.append(user)
    await session.commit()
    return {"message": "Successfully joined project"}


@router.post("/image-upload")
@limiter.limit("10/minute")
async def upload_project_image(
    request: Request,
    file: Annotated[UploadFile, File()],
    _: Annotated[User, Depends(get_current_user)],
):
    """Upload a project thumbnail image and return its durable public URL."""
    filename = await _save_project_image(file)
    return {"url": public_url(request, f"project-images/{filename}")}


@router.delete("/{project_id}/collaborators/{user_id}")
async def remove_project_collaborator(
    project_id: Annotated[UUID, FastAPIPath(title="Project ID")],
    user_id: Annotated[UUID, FastAPIPath(title="Collaborator user ID")],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Remove a collaborator from a project. Owners can remove anyone; collaborators can leave."""
    project = await scalar_one_or_none(
        session,
        select(Project)
        .where(Project.id == project_id)
        .options(selectinload(Project.collaborators))
        .with_for_update(),
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    can_remove = project.owner_id == user.id or user_id == user.id
    if not can_remove:
        raise BAD_ACCESS

    if user_id == project.owner_id:
        raise HTTPException(status_code=400, detail="Project owner cannot be removed")

    original_count = len(project.collaborators)
    project.collaborators = [c for c in project.collaborators if c.id != user_id]
    if len(project.collaborators) == original_count:
        raise HTTPException(status_code=404, detail="Collaborator not found")

    await session.commit()
    return {"message": "Collaborator removed"}


@router.post("/{project_id}/transfer-owner")
async def transfer_project_owner(
    project_id: Annotated[UUID, FastAPIPath(title="Project ID")],
    new_owner_id: Annotated[UUID, Body(embed=True)],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Transfer project ownership to an existing collaborator."""
    project = await scalar_one_or_none(
        session,
        select(Project)
        .where(Project.id == project_id)
        .options(selectinload(Project.collaborators))
        .with_for_update(),
    )
    if not project or project.owner_id != user.id:
        raise BAD_ACCESS

    new_owner = next((c for c in project.collaborators if c.id == new_owner_id), None)
    if not new_owner:
        raise HTTPException(status_code=400, detail="New owner must be a collaborator")

    old_owner = await session.get(User, user.id)
    if not old_owner:
        raise BAD_AUTH

    project.collaborators = [c for c in project.collaborators if c.id != new_owner_id]
    if old_owner not in project.collaborators:
        project.collaborators.append(old_owner)
    project.owner_id = new_owner_id

    invalid_votes = await scalar_all(
        session,
        select(Vote).where(
            Vote.voter_id == new_owner_id,
            Vote.project_id == project.id,
            Vote.event_id == project.event_id,
        ),
    )
    for vote in invalid_votes:
        session.add(
            VoteAuditLog(
                voter_id=vote.voter_id,
                actor_id=user.id,
                project_id=vote.project_id,
                event_id=vote.event_id,
                vote_id=vote.id,
                action="delete",
                ip_address=vote.ip_address,
                user_agent=vote.user_agent,
                reason="owner_transfer",
            )
        )
        await session.delete(vote)

    await session.commit()
    await cache_delete(f"leaderboard:{project.event_id}")
    return {"message": "Project owner transferred"}


@router.put("/{project_id}")
async def update_project(
    project_id: Annotated[UUID, FastAPIPath(title="Project ID")],
    project_update: ProjectUpdate,
    background_tasks: BackgroundTasks,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Update a project and re-schedule background validation."""
    project = await scalar_one_or_none(
        session,
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.votes),
            selectinload(Project.owner),
            selectinload(Project.collaborators),
        ),
    )
    if not project or project.owner_id != user.id:
        raise BAD_ACCESS

    event = await session.get(Event, project.event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    if event.projects_locked and not project.is_draft:
        raise PROJECT_LOCKED

    update_data = project_update.model_dump(exclude_unset=True, exclude_none=True)
    confirmed = update_data.pop("checklist_confirmed", None)
    if update_data.pop("is_draft", None) is False:
        if project.is_draft:
            validate_checklist(confirmed, event)
        project.is_draft = False
    project.sqlmodel_update(update_data)
    # Checked against the project as it will be after this update; nothing is
    # committed if these raise.
    if not project.is_draft:
        validate_demo_field(project.demo, event)
        validate_ai_declaration(project.ai_declaration, project.ai_under_limit, event)
    await seat_late_project(session, project)
    # Reset to pending so the UI reflects that re-validation is in progress
    project.validation_status = (
        ValidationStatus.PENDING if needs_validation(project) else ValidationStatus.VALID
    )
    project.validation_message = ""

    await session.commit()
    await session.refresh(project)

    if needs_validation(project):
        background_tasks.add_task(_run_background_validation, project.id)
    return ProjectPublic.model_validate(project)


@router.delete("/{project_id}")
async def delete_project(
    project_id: Annotated[UUID, FastAPIPath(title="Project ID")],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Delete a project."""
    project = await session.get(Project, project_id)
    can_remove_any_project = has_admin_permission(
        user,
        PlatformAdminPermission.REMOVE_PROJECTS.value,
    )
    if not project or (project.owner_id != user.id and not can_remove_any_project):
        raise BAD_ACCESS

    # Platform admins can still clear out spam or test entries mid-event
    event = await session.get(Event, project.event_id)
    if (
        event
        and event.projects_locked
        and not project.is_draft
        and not can_remove_any_project
    ):
        raise PROJECT_LOCKED

    await session.delete(project)
    await session.commit()
    return {"message": "Project deleted"}


@router.get("/{project_id}")
async def get_project_endpoint(
    project_id: Annotated[UUID, FastAPIPath(title="Project ID")],
    session: Annotated[AsyncSession, Depends(get_ro_session)],
) -> ProjectPublic:
    """Get a project by ID."""
    project = await scalar_one_or_none(
        session,
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.votes),
            selectinload(Project.owner),
            selectinload(Project.collaborators),
        ),
    )
    if not project or project.is_draft:
        raise HTTPException(status_code=404, detail="Project not found")
    return ProjectPublic.model_validate(project)


@router.post("/validate")
@limiter.limit("10/minute")
async def validate_project(
    request: Request,
    project_id: Annotated[UUID, Query(description="Project ID to validate")],
    background_tasks: BackgroundTasks,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(get_current_user)],
) -> ValidationResult:
    """Trigger re-validation for a project and return the current (pre-run) status.

    The actual validation runs asynchronously after this response. Poll
    GET /projects/{id} to see the updated validation_status once done.
    """
    project = await session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.owner_id != user.id:
        raise BAD_ACCESS
    if not needs_validation(project):
        return ValidationResult(valid=True, message="Nothing to check until a repo is linked")

    project.validation_status = ValidationStatus.PENDING
    project.validation_message = ""
    await session.commit()

    background_tasks.add_task(_run_background_validation, project.id)
    return ValidationResult(valid=True, message="Validation queued")
