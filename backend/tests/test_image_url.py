from types import SimpleNamespace

from podium.routers import projects


def _url(monkeypatch, public_api_url):
    monkeypatch.setattr(
        projects, "settings", SimpleNamespace(public_api_url=public_api_url)
    )
    request = SimpleNamespace(base_url="http://internal:8000/")
    return projects._public_project_image_url(request, "a.png")


def test_image_url_uses_request_address_by_default(monkeypatch):
    assert _url(monkeypatch, "") == "http://internal:8000/project-images/a.png"


def test_image_url_uses_configured_public_address(monkeypatch):
    assert (
        _url(monkeypatch, "https://example.org/api")
        == "https://example.org/api/project-images/a.png"
    )
