"""Todas as entidades tem diretorio de acesso: criado a partir do nome quando o campo fica vazio."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, Entity
from appgenesis.routes.entities import create_handler, update_handler
from appgenesis.services.login_directory import build_login_directory_v1, is_valid_login_directory_v1

FORM = {
    "tax_id": "000000000", "email": "geral@example.test", "responsible_name": "Pessoa Teste", "door_number": "1",
    "address": "Rua Teste", "city": "Braga", "freguesia": "Teste", "postal_code": "0000-000", "country": "Portugal",
    "phone": "+351900000000",
}


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine)
    with maker() as session:
        session.add_all([
            Entity(id=1, name="Entidade Um", login_directory="ja-definido"),
            Entity(id=2, name="Igreja São João"),
        ])
        session.commit()
    yield maker
    engine.dispose()


@pytest.fixture()
def client(factory, monkeypatch):
    user = {"id": 1, "login_email": "admin@example.test"}
    allowed = {"can_manage_tenant_structure": True, "can_create_legacy_entities": True}
    for module in (create_handler, update_handler):
        monkeypatch.setattr(module, "SessionLocal", factory)
        monkeypatch.setattr(module, "get_current_user", lambda *_: user)
        monkeypatch.setattr(module, "get_session_entity_id", lambda *_: 1)
        monkeypatch.setattr(module, "is_admin_user", lambda *_: True)
        monkeypatch.setattr(module, "get_user_entity_permissions", lambda *_: allowed)
    monkeypatch.setattr(update_handler, "is_entity_within_permissions", lambda *_: True)
    monkeypatch.setattr(create_handler, "get_page_data", lambda *_, **__: {})
    monkeypatch.setattr(create_handler, "get_user_personal_data", lambda *_: {})
    monkeypatch.setattr(create_handler, "ensure_support_account", lambda *_: None)
    monkeypatch.setattr(create_handler, "copy_menu_template_to_entity_v1", lambda *_: None)
    app = FastAPI()
    app.include_router(create_handler.router)
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


def _directory(factory, name):
    with factory() as session:
        return session.query(Entity).filter(Entity.name == name).one().login_directory


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Igreja São João", "igrejasaojoao"),
        ("Entidade & Filhos, Lda.", "entidadefilhoslda"),
        ("AB", "entidade"),
        ("日本", "entidade"),
        ("Uma entidade com um nome mesmo muito comprido", "umaentidadecomumnomemesmom"),
    ],
)
def test_directory_from_name_is_always_valid(factory, name, expected):
    with factory() as session:
        value = build_login_directory_v1(session, name)
    assert value == expected
    assert is_valid_login_directory_v1(value)


def test_repeated_names_get_a_number(factory):
    with factory() as session:
        session.add(Entity(id=5, name="Outra", login_directory="nova"))
        session.commit()
        assert build_login_directory_v1(session, "Nova") == "nova-2"
        assert build_login_directory_v1(session, "Nova", ignore_entity_id=5) == "nova"
        session.add(Entity(id=6, name="Mais outra", login_directory="nova-2"))
        session.commit()
        assert build_login_directory_v1(session, "Nova") == "nova-3"


def test_new_entity_without_directory_gets_one(client, factory):
    assert client.post("/entities/new", data={**FORM, "name": "Nova Entidade"}).status_code == 303
    assert _directory(factory, "Nova Entidade") == "novaentidade"


def test_new_entity_keeps_the_directory_that_was_written(client, factory):
    data = {**FORM, "name": "Nova Entidade", "login_directory": "@Escolhido"}
    assert client.post("/entities/new", data=data).status_code == 303
    assert _directory(factory, "Nova Entidade") == "escolhido"


def test_saving_the_entity_never_leaves_it_without_directory(client, factory):
    data = {**FORM, "entity_id": "2", "name": "Igreja São João", "login_directory": ""}
    assert client.post("/entities/update", data=data).status_code == 303
    assert _directory(factory, "Igreja São João") == "igrejasaojoao"


@pytest.mark.parametrize("written", ["", "@"])
def test_blank_field_keeps_the_current_directory(client, factory, written):
    data = {**FORM, "entity_id": "1", "name": "Entidade Um", "login_directory": written}
    assert client.post("/entities/update", data=data).status_code == 303
    assert _directory(factory, "Entidade Um") == "ja-definido"

def test_migration_fills_only_the_missing_ones(factory):
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "entity_login_directory02.py"
    spec = importlib.util.spec_from_file_location("entity_login_directory02", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with factory() as session:
        session.add(Entity(id=3, name="Igreja Sao Joao"))
        session.commit()
        expected = build_login_directory_v1(session, "Igreja São João")
        connection = session.connection()
        with Operations.context(MigrationContext.configure(connection)):
            migration.context = type("Online", (), {"is_offline_mode": staticmethod(lambda: False)})
            migration.upgrade()
            migration.upgrade()
        session.commit()
    assert _directory(factory, "Entidade Um") == "ja-definido"
    assert _directory(factory, "Igreja São João") == expected
    assert _directory(factory, "Igreja Sao Joao") == f"{expected}-2"
