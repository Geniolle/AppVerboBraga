from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from appgenesis.domains.auth.use_cases import LoginFailure, LoginSuccess, PasswordResetMessage
from appgenesis.models import AuthAttemptBucket
from appgenesis.routes.auth import password_reset_handlers, session_handlers
from appgenesis.services import auth_attempts
from appgenesis.start_web import docker_gateway


@pytest.fixture()
def store(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'attempts.db').as_posix()}")
    AuthAttemptBucket.__table__.create(engine)
    clock = [1000]
    monkeypatch.setattr(auth_attempts, "time", lambda: clock[0])
    monkeypatch.setattr(auth_attempts, "randbelow", lambda _: 1)
    yield sessionmaker(bind=engine), clock
    engine.dispose()


def _reserve(factory, action, email, host):
    with factory() as session:
        request = SimpleNamespace(client=SimpleNamespace(host=host))
        return auth_attempts.reserve_auth_attempt(session, request, action, email).retry_after


def test_login_account_limit_is_shared_across_ips_and_normalized(store):
    factory, clock = store
    for index in range(10):
        assert _reserve(factory, "login", " Pessoa@Example.test ", f"192.0.2.{index + 1}") is None
    assert _reserve(factory, "login", "pessoa@example.test", "192.0.2.20") == 900
    assert _reserve(factory, "login", "outra@example.test", "192.0.2.20") is None
    assert _reserve(factory, "password_reset", "pessoa@example.test", "192.0.2.20") is None
    clock[0] += 899
    assert _reserve(factory, "login", "pessoa@example.test", "192.0.2.20") == 1
    clock[0] += 1
    assert _reserve(factory, "login", "pessoa@example.test", "192.0.2.20") is None


def test_login_ip_limit_covers_multiple_accounts_and_ipv6_addresses(store):
    factory, clock = store
    for index in range(90):
        assert _reserve(factory, "login", f"person{index}@example.test", f"2001:db8:20:30::{index + 1}") is None
    assert _reserve(factory, "login", "extra@example.test", "2001:db8:20:30::100") == 300
    assert _reserve(factory, "login", "extra@example.test", "2001:db8:20:31::100") is None
    clock[0] += 300
    assert _reserve(factory, "login", "extra@example.test", "2001:db8:20:30::100") is None


def test_successful_login_releases_only_the_original_account_reservation(store):
    factory, clock = store
    request = SimpleNamespace(client=SimpleNamespace(host="192.0.2.1"))
    email = "pessoa@example.test"
    with factory() as session:
        for _ in range(12):
            reservation = auth_attempts.reserve_auth_attempt(session, request, "login", email)
            assert reservation.retry_after is None
            reservation.release_account(session)
        old = auth_attempts.reserve_auth_attempt(session, request, "login", email)
        clock[0] += 900
        for _ in range(10):
            assert auth_attempts.reserve_auth_attempt(session, request, "login", email).retry_after is None
        old.release_account(session)
        assert auth_attempts.reserve_auth_attempt(session, request, "login", email).retry_after == 900


def test_concurrent_reset_reservations_cannot_exceed_account_limit(store):
    factory, _ = store
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda number: _reserve(factory, "password_reset", "pessoa@example.test", f"192.0.2.{number}"),
            range(1, 13),
        ))
    assert results.count(None) == 3
    assert results.count(900) == 9
    with factory() as session:
        keys = session.scalars(select(AuthAttemptBucket.bucket_key)).all()
    assert all(len(key) == 64 and key.isalnum() for key in keys)


def test_ip_seen_by_limiter_through_trusted_docker_proxy():
    gateway = docker_gateway(
        "Iface Destination Gateway Flags RefCnt Use Metric Mask\n"
        "eth0 00000000 010016AC 0003 0 0 0 00000000\n"
        "eth0 000016AC 00000000 0001 0 0 0 0000FFFF\n"
    )
    assert gateway == "172.22.0.1"
    app = FastAPI()

    @app.get("/origin")
    def origin(request: Request):
        return auth_attempts._client_bucket(request)

    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=gateway)
    headers = {"X-Forwarded-For": "192.0.2.10, 192.0.2.20"}
    with TestClient(app, client=(gateway, 12345)) as proxy:
        assert proxy.get("/origin", headers=headers).json() == "192.0.2.20"
    with TestClient(app, client=("172.22.0.5", 12345)) as peer:
        assert peer.get("/origin", headers=headers).json() == "172.22.0.5"


def test_login_returns_retry_after_without_authenticating_over_limit(store, monkeypatch):
    factory, _ = store
    calls = []

    def login(session, request, form):
        calls.append(form.email)
        return LoginFailure(
            error="Credenciais inválidas.", email=form.email, mode="login", login_data={}, status_code=401
        )

    monkeypatch.setattr(session_handlers, "SessionLocal", factory)
    monkeypatch.setattr(session_handlers, "execute_login", login)
    monkeypatch.setattr(session_handlers, "render_login", lambda request, **kwargs: HTMLResponse(
        kwargs["error"], status_code=kwargs["status_code"]
    ))
    app = FastAPI()
    app.include_router(session_handlers.router)
    with TestClient(app) as client:
        for _ in range(10):
            response = client.post("/login", data={"email": "pessoa@example.test", "password": "incorreta"})
            assert response.status_code != 429
        blocked = client.post("/login", data={"email": "PESSOA@example.test", "password": "incorreta"})

    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "900"
    assert len(calls) == 10


def test_successful_logins_do_not_spend_the_account_failure_budget(store, monkeypatch):
    factory, _ = store
    result = LoginSuccess(SimpleNamespace(id=1), "Pessoa", {"id": 1}, (1, 1, "version"))
    monkeypatch.setattr(session_handlers, "SessionLocal", factory)
    monkeypatch.setattr(session_handlers, "execute_login", lambda *_: result)
    monkeypatch.setattr(session_handlers, "_finish_login", lambda *_: HTMLResponse(status_code=200))
    app = FastAPI()
    app.include_router(session_handlers.router)

    with TestClient(app) as client:
        for _ in range(12):
            assert client.post("/login", data={"email": "pessoa@example.test", "password": "valid"}).status_code == 200


def test_reset_response_uniform_when_delivery_fails_and_throttled_after_three(store, monkeypatch):
    factory, _ = store
    calls = []

    def prepare(session, base_url, email, login_directory):
        calls.append(email)
        if email == "pessoa@example.test":
            return [PasswordResetMessage(email, "Pessoa", "https://testserver/password/reset")]
        return []

    monkeypatch.setattr(password_reset_handlers, "SessionLocal", factory)
    monkeypatch.setattr(password_reset_handlers, "prepare_password_reset_messages", prepare)
    monkeypatch.setattr(password_reset_handlers, "send_password_reset_email", lambda *_: (False, "Erro SMTP"))
    app = FastAPI()
    app.include_router(password_reset_handlers.router)
    with TestClient(app) as client:
        existing = client.post("/password/forgot", data={"email": "pessoa@example.test"})
        missing = client.post("/password/forgot", data={"email": "outra@example.test"})
        assert existing.status_code == missing.status_code == 200
        assert existing.text == missing.text
        for _ in range(2):
            assert client.post("/password/forgot", data={"email": "pessoa@example.test"}).status_code == 200
        blocked = client.post("/password/forgot", data={"email": "PESSOA@example.test"})

    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "900"
    assert calls.count("pessoa@example.test") == 3
