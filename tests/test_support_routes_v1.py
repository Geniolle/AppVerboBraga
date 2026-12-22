"""Rotas de Suporte: criar, responder e alterar estado (escopo por entidade e Owner)."""

from __future__ import annotations

from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, Entity, SupportMessage, SupportTicket
import importlib

support_router_module = importlib.import_module("appgenesis.routes.support.router")

ENTITY_LEGACY = 1
ENTITY_OTHER = 2
OWNER_ENTITY = 1000
USER = {"id": 10, "full_name": "Ana", "login_email": "ana@x.pt"}


@pytest.fixture()
def env(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as seed:
        seed.add_all(
            [
                Entity(id=ENTITY_LEGACY, name="Legada", is_active=True),
                Entity(id=ENTITY_OTHER, name="Outra", is_active=True),
            ]
        )
        seed.commit()

    state = {"user": dict(USER), "entity_id": ENTITY_LEGACY, "is_owner": False, "menus": {"servicos_e_suporte"}}
    module = support_router_module
    monkeypatch.setattr(module, "resolve_allowed_menu_keys_v1", lambda session, **kwargs: state["menus"])
    monkeypatch.setattr(module, "SessionLocal", factory)
    monkeypatch.setattr(module, "get_current_user", lambda request, session: state["user"])
    monkeypatch.setattr(module, "get_session_entity_id", lambda request: state["entity_id"])
    monkeypatch.setattr(
        module,
        "get_user_entity_permissions",
        lambda session, user_id, email, entity_id: {"can_manage_tenant_structure": state["is_owner"]},
    )
    yield SimpleNamespace(factory=factory, state=state, request=SimpleNamespace(session={}))
    engine.dispose()


def _query(response) -> dict[str, list[str]]:
    return parse_qs(urlparse(response.headers["location"]).query)


def _open_ticket(env, entity_id=ENTITY_LEGACY, subject="Sem acesso"):
    env.state["entity_id"] = entity_id
    support_router_module.create_support_ticket_handler(
        env.request, subject=subject, category="Acesso/login", related_menu_key="", body="Erro ao entrar."
    )
    with env.factory() as session:
        return max(row.id for row in session.query(SupportTicket).all())


def test_legacy_entity_creates_ticket(env):
    response = support_router_module.create_support_ticket_handler(
        env.request, subject="Sem acesso", category="Acesso/login", related_menu_key="", body="Erro."
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith("#suporte-card")
    assert _query(response)["support_success"] == ["Solicitação enviada."]
    with env.factory() as session:
        row = session.query(SupportTicket).one()
        assert row.entity_id == ENTITY_LEGACY
        assert row.created_by_email == "ana@x.pt"


def test_create_without_entity_is_refused(env):
    env.state["entity_id"] = None
    response = support_router_module.create_support_ticket_handler(
        env.request, subject="x", category="Outro", related_menu_key="", body="y"
    )
    assert "support_error" in _query(response)
    with env.factory() as session:
        assert session.query(SupportTicket).count() == 0


def test_create_with_invalid_input_shows_error_and_stores_nothing(env):
    response = support_router_module.create_support_ticket_handler(
        env.request, subject="", category="Outro", related_menu_key="", body="y"
    )
    assert "Assunto obrigatório" in _query(response)["support_error"][0]
    with env.factory() as session:
        assert session.query(SupportTicket).count() == 0


def test_anonymous_create_redirects_to_login(env):
    env.state["user"] = None
    response = support_router_module.create_support_ticket_handler(
        env.request, subject="x", category="Outro", related_menu_key="", body="y"
    )
    assert response.status_code == 302
    assert response.headers["location"].startswith("/login")


def test_legacy_entity_cannot_reply_to_other_entity_ticket(env):
    ticket_id = _open_ticket(env, entity_id=ENTITY_OTHER)
    env.state["entity_id"] = ENTITY_LEGACY
    response = support_router_module.reply_support_ticket_handler(env.request, ticket_id=str(ticket_id), body="oi")
    assert _query(response)["support_error"] == ["Solicitação não encontrada."]
    with env.factory() as session:
        assert session.query(SupportMessage).filter_by(ticket_id=ticket_id).count() == 1


def test_legacy_entity_replies_to_own_ticket(env):
    ticket_id = _open_ticket(env)
    response = support_router_module.reply_support_ticket_handler(env.request, ticket_id=str(ticket_id), body="Ainda?")
    assert _query(response)["support_success"] == ["Mensagem enviada."]
    with env.factory() as session:
        last = session.query(SupportMessage).filter_by(ticket_id=ticket_id).order_by(SupportMessage.id.desc()).first()
        assert last.author_is_owner is False
        assert last.body == "Ainda?"


def test_owner_replies_to_any_ticket_as_owner(env):
    ticket_id = _open_ticket(env, entity_id=ENTITY_OTHER)
    env.state["is_owner"] = True
    env.state["entity_id"] = OWNER_ENTITY
    response = support_router_module.reply_support_ticket_handler(
        env.request, ticket_id=str(ticket_id), body="Resolvido?"
    )
    assert _query(response)["support_success"] == ["Mensagem enviada."]
    with env.factory() as session:
        last = session.query(SupportMessage).filter_by(ticket_id=ticket_id).order_by(SupportMessage.id.desc()).first()
        assert last.author_is_owner is True


def test_reply_to_non_numeric_ticket_id_is_not_found(env):
    response = support_router_module.reply_support_ticket_handler(env.request, ticket_id="abc", body="oi")
    assert _query(response)["support_error"] == ["Solicitação não encontrada."]


def test_non_owner_cannot_change_status(env):
    ticket_id = _open_ticket(env)
    response = support_router_module.change_support_ticket_status_handler(
        env.request, ticket_id=str(ticket_id), status_value="resolvido"
    )
    assert _query(response)["support_error"] == ["Apenas o Owner pode alterar o estado."]
    with env.factory() as session:
        assert session.get(SupportTicket, ticket_id).status == "aberto"


def test_owner_changes_status(env):
    ticket_id = _open_ticket(env)
    env.state["is_owner"] = True
    env.state["entity_id"] = OWNER_ENTITY
    response = support_router_module.change_support_ticket_status_handler(
        env.request, ticket_id=str(ticket_id), status_value="resolvido"
    )
    assert _query(response)["support_success"] == ["Estado atualizado."]
    with env.factory() as session:
        assert session.get(SupportTicket, ticket_id).status == "resolvido"


def test_owner_invalid_status_is_refused(env):
    ticket_id = _open_ticket(env)
    env.state["is_owner"] = True
    env.state["entity_id"] = OWNER_ENTITY
    response = support_router_module.change_support_ticket_status_handler(
        env.request, ticket_id=str(ticket_id), status_value="apagado"
    )
    assert "Estado inválido" in _query(response)["support_error"][0]
    with env.factory() as session:
        assert session.get(SupportTicket, ticket_id).status == "aberto"


def test_redirect_returns_to_servicos_e_suporte_casos(env):
    response = support_router_module.create_support_ticket_handler(
        env.request,
        subject="Via menu servicos",
        category="Outro",
        related_menu_key="",
        body="Teste.",
    )
    query = _query(response)
    assert query["menu"] == ["servicos_e_suporte"]
    assert "admin_tab" not in query
    assert "support_success" in query


def test_servicos_create_returns_to_inicio_without_ticket_selected(env):
    response = support_router_module.create_support_ticket_handler(
        env.request,
        subject="Novo",
        category="Outro",
        related_menu_key="",
        body="Teste.",
    )
    assert "support_ticket" not in _query(response)
    assert response.headers["location"].endswith("#suporte-card")


def test_servicos_reply_returns_to_discussao(env):
    ticket_id = _open_ticket(env)
    response = support_router_module.reply_support_ticket_handler(
        env.request, ticket_id=str(ticket_id), body="Ainda?"
    )
    assert response.headers["location"].endswith("#suporte-discussao-card")
    assert _query(response)["support_ticket"] == [str(ticket_id)]


def test_legacy_confirms_resolved_ticket_via_route(env):
    ticket_id = _open_ticket(env)
    env.state["is_owner"] = True
    env.state["entity_id"] = OWNER_ENTITY
    support_router_module.change_support_ticket_status_handler(
        env.request, ticket_id=str(ticket_id), status_value="resolvido"
    )
    env.state["is_owner"] = False
    env.state["entity_id"] = ENTITY_LEGACY
    response = support_router_module.confirm_support_ticket_handler(env.request, ticket_id=str(ticket_id))
    assert _query(response)["support_success"] == ["Pedido confirmado e fechado."]
    with env.factory() as session:
        assert session.get(SupportTicket, ticket_id).status == "fechado"


def test_confirm_of_other_entity_ticket_is_not_found(env):
    ticket_id = _open_ticket(env, entity_id=ENTITY_OTHER)
    env.state["entity_id"] = ENTITY_LEGACY
    response = support_router_module.confirm_support_ticket_handler(env.request, ticket_id=str(ticket_id))
    assert _query(response)["support_error"] == ["Solicitação não encontrada."]


def test_sem_o_menu_nao_abre_nem_responde_nem_confirma(env):
    ticket_id = _open_ticket(env)
    env.state["menus"] = {"home"}
    created = support_router_module.create_support_ticket_handler(
        env.request, subject="Outro", category="Acesso/login", related_menu_key="", body="Erro."
    )
    replied = support_router_module.reply_support_ticket_handler(env.request, str(ticket_id), body="Olá")
    confirmed = support_router_module.confirm_support_ticket_handler(env.request, str(ticket_id))
    for response in (created, replied, confirmed):
        assert _query(response)["support_error"] == ["Sem acesso ao suporte."]
    with env.factory() as session:
        assert session.query(SupportTicket).count() == 1
