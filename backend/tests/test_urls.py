from types import SimpleNamespace

from podium import urls
from podium.routers.auth import _sso_redirect_uri


def _request(base_url="http://internal:8000/"):
    return SimpleNamespace(base_url=base_url)


def _set_public_url(monkeypatch, value):
    monkeypatch.setattr(urls, "settings", SimpleNamespace(public_api_url=value))


def test_uses_request_address_by_default(monkeypatch):
    _set_public_url(monkeypatch, "")
    url = urls.public_url(_request(), "project-images/a.png")
    assert url == "http://internal:8000/project-images/a.png"


def test_uses_configured_public_address(monkeypatch):
    _set_public_url(monkeypatch, "https://example.org/api")
    url = urls.public_url(_request(), "project-images/a.png")
    assert url == "https://example.org/api/project-images/a.png"


def test_sso_callback_address(monkeypatch):
    _set_public_url(monkeypatch, "https://example.org/api")
    assert _sso_redirect_uri(_request()) == "https://example.org/api/auth/sso/callback"
    _set_public_url(monkeypatch, "")
    local = _request("http://127.0.0.1:8000/")
    assert _sso_redirect_uri(local) == "http://localhost:8000/auth/sso/callback"
