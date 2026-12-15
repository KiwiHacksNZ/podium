"""Public addresses for this API."""

from fastapi import Request

from podium.config import settings


def public_url(request: Request, path: str) -> str:
    """Absolute public URL for an API path. Uses PODIUM_PUBLIC_API_URL when set,
    otherwise the address the request came in on."""
    base = settings.public_api_url or str(request.base_url)
    return f"{base.rstrip('/')}/{path}"
