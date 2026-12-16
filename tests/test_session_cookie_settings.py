from fastapi import Request
from fastapi.testclient import TestClient
import pytest

from appgenesis.app import create_app


@pytest.mark.parametrize(
    ("production", "secure"),
    [("true", True), ("on", True), ("sim", True), (" SIM ", True), ("false", False)],
)
def test_session_cookie_secure_flag(monkeypatch, production, secure):
    monkeypatch.setenv("PRODUCTION", production)
    app = create_app()

    @app.get("/_test/session-cookie")
    def set_session(request: Request):
        request.session["test"] = True
        return {"ok": True}

    response = TestClient(app, base_url="https://testserver").get("/_test/session-cookie")

    assert response.status_code == 200
    attributes = response.headers["set-cookie"].lower().split("; ")[1:]
    assert ("secure" in attributes) is secure
