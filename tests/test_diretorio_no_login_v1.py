"""Diretorio de acesso da entidade no login (docs/specs/modelo-dados-multi-tenant.md, seccao 6)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.middleware.sessions import SessionMiddleware

import appgenesis.services.auth as auth_service
from appgenesis.domains.auth.entity_login import set_entity_user_password
from appgenesis.domains.auth.use_cases import prepare_password_reset_messages
from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User
from appgenesis.routes.auth import pages, password_reset_handlers, session_handlers
from appgenesis.services.entities import apply_entity_form_data_v1, clean_entity_form_data_v1
from appgenesis.services.login_directory import (
    LOGIN_DIRECTORY_COOKIE_V1 as COOKIE,
    find_entity_by_login_directory_v1,
    validate_login_directory_v1,
)

EMAIL = "pessoa@example.test"
PASSWORD_ONE = "senha-forte-1"
PASSWORD_TWO = "senha-forte-2"


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine)
    with maker() as session:
        session.add_all(
            [
                Entity(id=1, name="Entidade Um", login_directory="entidade-um", logo_url="/static/entities/um.png"),
                Entity(id=2, name="Entidade Dois", login_directory="dois2"),
                Entity(id=3, name="Entidade Inativa", login_directory="inativa", is_active=False),
            ]
        )
        session.add(Member(id=1, full_name="Pessoa Teste", primary_phone="+351900000000", email=EMAIL))
        session.flush()
        session.add_all([MemberEntity(member_id=1, entity_id=e, status="active") for e in (1, 2)])
        session.add(User(id=1, member_id=1, login_email=EMAIL, password_hash="legado", account_status="active"))
        session.add_all([EntityMember(entity_id=e, id=1, full_name="Pessoa Teste") for e in (1, 2)])
        session.flush()
        session.add_all([EntityUser(entity_id=e, id=1, member_id=1, login_email=EMAIL) for e in (1, 2)])
        session.flush()
        set_entity_user_password(session, 1, 1, PASSWORD_ONE)
        set_entity_user_password(session, 2, 1, PASSWORD_TWO)
        session.commit()
    yield maker
    engine.dispose()


@pytest.fixture()
def client(factory, monkeypatch):
    for module in (auth_service, pages, session_handlers, password_reset_handlers):
        monkeypatch.setattr(module, "SessionLocal", factory)
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test")
    app.include_router(pages.router)
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


def _login(client, password, directory=""):
    return client.post("/login", data={"email": EMAIL, "password": password, "login_directory": directory})


@pytest.mark.parametrize("directory", ["entidade-um", "@Entidade-Um", " ENTIDADE-UM "])
def test_directory_enters_that_entity_and_is_remembered(client, directory):
    response = _login(client, PASSWORD_ONE, directory)
    assert response.status_code == 303
    assert client.cookies[COOKIE] == "entidade-um"
    cookie = next(c for c in response.headers.get_list("set-cookie") if c.startswith(COOKIE))
    assert "HttpOnly" in cookie


def test_password_of_another_entity_is_refused(client):
    assert _login(client, PASSWORD_TWO, "entidade-um").status_code == 401
    assert _login(client, PASSWORD_TWO, "dois2").status_code == 303


def test_blank_directory_works_as_before_and_forgets_the_saved_one(client):
    client.cookies.set(COOKIE, "entidade-um")
    response = _login(client, PASSWORD_TWO)
    assert response.status_code == 303
    assert any(c.startswith(f'{COOKIE}=""') for c in response.headers.get_list("set-cookie"))


def test_same_password_in_two_entities_only_asks_without_directory(client, factory):
    with factory() as session:
        set_entity_user_password(session, 2, 1, PASSWORD_ONE)
        session.commit()
    choice = _login(client, PASSWORD_ONE)
    assert choice.status_code == 200
    assert "Escolher entidade" in choice.text
    assert _login(client, PASSWORD_ONE, "dois2").status_code == 303


def test_every_failure_looks_the_same(client):
    """Entidade inexistente, inativa, mal escrita ou palavra-passe errada: mesma resposta e sem nome."""
    pages_seen = set()
    for directory in ("entidade-um", "nao-existe", "inativa", "x y"):
        response = _login(client, "errada-123", directory)
        assert response.status_code == 401
        assert "Credenciais inválidas." in response.text
        assert "login-entity" not in response.text
        assert COOKIE not in client.cookies
        pages_seen.add(response.text.replace(f'value="{directory}"', 'value=""'))
    assert len(pages_seen) == 1


def test_link_opens_login_filled_with_name_and_logo(client):
    response = client.get("/entrar/Entidade-Um")
    assert (response.status_code, response.headers["location"]) == (302, "/login")
    page = client.get("/login").text
    assert 'name="login_directory"' not in page  # campo Entidade removido do login
    assert "Entidade Um" in page
    assert "/static/entities/um.png" in page


@pytest.mark.parametrize("directory", ["nao-existe", "inativa", "a"])
def test_unknown_link_opens_the_plain_login(client, directory):
    response = client.get(f"/entrar/{directory}")
    assert (response.status_code, response.headers["location"]) == (302, "/login")
    assert COOKIE not in client.cookies
    assert "login-entity" not in client.get("/login").text


def test_saved_directory_that_no_longer_exists_is_ignored(client):
    client.cookies.set(COOKIE, "antigo")
    page = client.get("/login").text
    assert "antigo" not in page
    assert "login-entity" not in page


def test_other_directory_hides_the_saved_entity_name(client):
    client.cookies.set(COOKIE, "entidade-um")
    page = _login(client, "errada-123", "dois2").text
    assert "login-entity" not in page


def test_password_reset_only_reaches_the_given_entity(factory):
    with factory() as session:
        assert len(prepare_password_reset_messages(session, "https://x.test", EMAIL)) == 2
        assert len(prepare_password_reset_messages(session, "https://x.test", EMAIL, "@dois2")) == 1
        assert prepare_password_reset_messages(session, "https://x.test", EMAIL, "nao-existe") == []


def test_password_reset_page_is_filled_and_answers_the_same(client, monkeypatch):
    seen = []
    monkeypatch.setattr(password_reset_handlers, "_send_password_reset", lambda *args: seen.append(args[1:]))
    client.cookies.set(COOKIE, "dois2")
    assert 'name="login_directory"' not in client.get("/password/forgot").text  # campo Entidade removido
    known = client.post("/password/forgot", data={"email": EMAIL, "login_directory": "dois2"})
    unknown = client.post("/password/forgot", data={"email": EMAIL, "login_directory": "nao-existe"})
    assert known.text == unknown.text
    assert seen == [(EMAIL, "dois2"), (EMAIL, "nao-existe")]


def test_entity_form_validation(factory):
    with factory() as session:
        assert validate_login_directory_v1(session, "") == ""
        assert validate_login_directory_v1(session, "nova-entidade") == ""
        assert validate_login_directory_v1(session, "entidade-um", ignore_entity_id=1) == ""
        assert "Já existe" in validate_login_directory_v1(session, "entidade-um", ignore_entity_id=2)
        assert "Já existe" in validate_login_directory_v1(session, "inativa")
        for value in ("ab", "a" * 31, "com espaço", "ação", "-inicio", "fim-", "a/b"):
            assert "inválido" in validate_login_directory_v1(session, value), value


def test_forms_without_the_field_keep_the_saved_directory(factory):
    with factory() as session:
        entity = session.get(Entity, 1)
        without_field, _ = clean_entity_form_data_v1(name="Entidade Um")
        apply_entity_form_data_v1(entity, without_field)
        assert entity.login_directory == "entidade-um"
        with_field, _ = clean_entity_form_data_v1(name="Entidade Um", login_directory="@Novo-Nome")
        apply_entity_form_data_v1(entity, with_field)
        assert entity.login_directory == "novo-nome"
        cleared, _ = clean_entity_form_data_v1(name="Entidade Um", login_directory="")
        apply_entity_form_data_v1(entity, cleared)
        assert entity.login_directory is None


def test_database_refuses_repeated_directory(factory):
    with factory() as session:
        session.add(Entity(id=9, name="Outra", login_directory="dois2"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_inactive_entity_is_never_found(factory):
    with factory() as session:
        assert find_entity_by_login_directory_v1(session, "inativa") is None
        assert find_entity_by_login_directory_v1(session, "@dois2").id == 2
