import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from appgenesis.app import create_app
from appgenesis.routes.auth import oauth_handlers


@pytest.fixture()
def client():
    app = create_app()

    @app.api_route("/_test/write", methods=["POST", "PUT", "PATCH", "DELETE"])
    def write():
        return {"saved": True}

    with TestClient(app, base_url="https://app.example.test") as test_client:
        yield test_client


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_same_origin_writes_pass_and_writes_without_origin_are_rejected(client, method):
    assert client.request(method, "/_test/write", headers={"Origin": "https://app.example.test"}).json() == {
        "saved": True
    }
    rejected = client.request(method, "/_test/write")
    assert rejected.status_code == 403
    assert rejected.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("headers", [
    {"Origin": "https://app.example.test:443", "Sec-Fetch-Site": "same-origin"},
    {"Referer": "https://app.example.test/profile?menu=dados"},
    {"Sec-Fetch-Site": "same-origin"},
])
def test_same_origin_browser_forms_and_fetch_pass(client, headers):
    assert client.post("/_test/write", headers=headers).status_code == 200


@pytest.mark.parametrize("headers", [
    {"Origin": "https://outside.example"},
    {"Origin": "https://app.example.test.outside.example"},
    {"Origin": "http://app.example.test"},
    {"Origin": "https://app.example.test:8443"},
    {"Origin": "https://outside.example@app.example.test"},
    {"Origin": "https://app.example.test/profile"},
    {"Origin": "null", "Referer": "https://app.example.test/profile"},
    {"Referer": "https://outside.example/profile"},
    {"Sec-Fetch-Site": "same-site"},
    {"Sec-Fetch-Site": "cross-site", "Origin": "https://app.example.test"},
    {"Sec-Fetch-Site": "same-site", "Origin": "https://app.example.test"},
    [("Origin", "https://app.example.test"), ("Origin", "https://outside.example")],
])
def test_foreign_or_ambiguous_origins_are_rejected(client, headers):
    assert client.post("/_test/write", headers=headers).status_code == 403


@pytest.mark.parametrize("path", [
    "/login", "/signup", "/password/forgot", "/password/reset", "/users/invite/accept", "/logout",
])
def test_authentication_writes_are_guarded_before_form_processing(client, path):
    assert client.post(path).status_code == 403
    if path != "/logout":
        assert client.post(path, headers={"Origin": "https://app.example.test"}).status_code == 422


def test_oauth_get_callback_can_reach_oauth_handler(client, monkeypatch):
    monkeypatch.setattr(oauth_handlers, "get_oauth_client", lambda _: None)
    response = client.get(
        "/oauth/callback/google", headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers["location"].startswith("/login?")


def test_only_trusted_forwarding_supplies_the_https_scheme_for_origin_comparison():
    app = create_app()

    @app.post("/_test/write")
    def write():
        return {"saved": True}

    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="172.22.0.1")
    headers = {"Origin": "https://app.example.test", "X-Forwarded-Proto": "https"}
    with TestClient(app, base_url="http://app.example.test", client=("172.22.0.1", 12345)) as proxy:
        assert proxy.post("/_test/write", headers=headers).status_code == 200
    with TestClient(app, base_url="http://app.example.test", client=("172.22.0.5", 12345)) as peer:
        assert peer.post("/_test/write", headers=headers).status_code == 403
