import pytest
from fastapi import HTTPException
from starlette.requests import Request

from podium.config import settings
from podium.routers.ruru import RuruProject, RuruProjects, require_ruru_token


def request_with(authorization: str | None) -> Request:
    headers = [(b"authorization", authorization.encode())] if authorization else []
    return Request({"type": "http", "headers": headers})


@pytest.fixture
def token():
    settings.set("ruru_token", "s3cret-token")
    yield "s3cret-token"
    settings.set("ruru_token", "")


def status_of(authorization: str | None) -> int | None:
    try:
        require_ruru_token(request_with(authorization))
    except HTTPException as exc:
        return exc.status_code
    return None


def test_route_does_not_exist_until_a_token_is_set():
    settings.set("ruru_token", "")
    assert status_of(None) == 404
    # Even a header that looks right must not open an unconfigured route
    assert status_of("Bearer ") == 404


def test_missing_or_wrong_token_is_refused(token):
    assert status_of(None) == 401
    assert status_of("Bearer nope") == 401
    assert status_of("Bearer ") == 401
    assert status_of(token) == 401
    assert status_of(f"Basic {token}") == 401


def test_right_token_passes(token):
    assert status_of(f"Bearer {token}") is None
    assert status_of(f"bearer {token}") is None


def test_feed_carries_nothing_personal():
    # Exact keys, so nobody adds names, emails or join codes by accident
    assert set(RuruProject.model_fields) == {"id", "name", "repo_url"}
    assert set(RuruProjects.model_fields) == {"projects", "synced_at"}
