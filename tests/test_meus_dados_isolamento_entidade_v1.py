"""Meus dados por entidade e por utilizador: testes de comportamento (POST real + leitura do banco).

Regra: os campos de Meus dados (ex.: conjuge, agregado) sao dados pessoais do utilizador NA entidade.
Nao podem sair da entidade nem aparecer para outro utilizador. Fonte unica: entity_members.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.app import create_app
from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User
from appgenesis.routes.profile.handlers import personal
from appgenesis.services.page import _resolve_actor_menu_process_maps
from appgenesis.services.profile import get_user_personal_data

AGREGADO_KEY = "quantity__meu_perfil__mult_custom_nome_do_agregado"

MEU_PERFIL_SETTING = {
    "key": "meu_perfil",
    "process_field_options": [
        {"key": "custom_tem_filhos", "label": "Tem filhos?"},
        {"key": "custom_nome_do_conjuge", "label": "Nome do conjuge"},
        {"key": "custom_nome_do_agregado", "label": "Nome do agregado"},
    ],
    "process_additional_fields": [
        {"key": "custom_tem_filhos", "label": "Tem filhos?", "field_type": "text"},
        {"key": "custom_nome_do_conjuge", "label": "Nome do conjuge", "field_type": "text"},
        {"key": "custom_nome_do_agregado", "label": "Nome do agregado", "field_type": "text"},
    ],
    "process_visible_fields": ["custom_tem_filhos", "custom_nome_do_conjuge", "custom_nome_do_agregado"],
    "process_visible_field_rows": [
        {"field_key": "custom_tem_filhos"},
        {"field_key": "custom_nome_do_conjuge"},
        {"field_key": "custom_nome_do_agregado"},
    ],
    "process_quantity_fields": [
        {
            "key": "mult_custom_nome_do_agregado",
            "mode": "multiply",
            "repeated_field_keys": ["custom_nome_do_agregado"],
            "max_items": 10,
        }
    ],
    "subsequent_fields": [
        {
            "key": "sub_tem_filhos_agregado",
            "operator": "equals",
            "field_key": "custom_nome_do_agregado",
            "target_type": "field",
            "trigger_field_key": "custom_tem_filhos",
            "trigger_value": "SIM",
        }
    ],
}


@pytest.fixture()
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        session.add_all([Entity(id=1, name="Entidade Um"), Entity(id=2, name="Entidade Dois")])
        session.add_all(
            [
                Member(id=1, full_name="Ana", primary_phone="+351900000001", email="ana@x.pt"),
                Member(id=2, full_name="Rui", primary_phone="+351900000002", email="rui@x.pt"),
            ]
        )
        session.flush()
        session.add_all(
            [
                MemberEntity(member_id=1, entity_id=1, status="active"),
                MemberEntity(member_id=1, entity_id=2, status="active"),
                MemberEntity(member_id=2, entity_id=1, status="active"),
                User(id=1, member_id=1, login_email="ana@x.pt", password_hash="x", account_status="active"),
                User(id=2, member_id=2, login_email="rui@x.pt", password_hash="x", account_status="active"),
            ]
        )
        session.flush()
        session.add_all(
            [
                EntityMember(entity_id=1, id=1, legacy_member_id=1, full_name="Ana", email="ana@x.pt"),
                EntityMember(entity_id=2, id=1, legacy_member_id=1, full_name="Ana", email="ana@x.pt"),
                EntityMember(entity_id=1, id=2, legacy_member_id=2, full_name="Rui", email="rui@x.pt"),
                EntityUser(entity_id=1, id=1, member_id=1, login_email="ana@x.pt"),
                EntityUser(entity_id=2, id=1, member_id=1, login_email="ana@x.pt"),
                EntityUser(entity_id=1, id=2, member_id=2, login_email="rui@x.pt"),
            ]
        )
        session.commit()

    state = {"user_id": 1, "entity_id": 1}
    monkeypatch.setattr(personal, "SessionLocal", factory)
    monkeypatch.setattr(personal, "_menu_action_denied_v1", lambda *args, **kwargs: False)
    monkeypatch.setattr(personal, "get_current_user", lambda request, session: {"id": state["user_id"]})
    monkeypatch.setattr(personal, "get_session_entity_id", lambda request: state["entity_id"])
    monkeypatch.setattr(personal, "get_sidebar_menu_settings", lambda session, *a, **k: [MEU_PERFIL_SETTING])
    client = TestClient(create_app(), headers={"Origin": "http://testserver"})
    yield client, factory, state
    engine.dispose()


def _save(client, *, tem_filhos="SIM", agregado=None, conjuge="", email="ana@x.pt", name="Ana"):
    form = {
        "full_name": name,
        "primary_phone": "+351900000001",
        "login_email": email,
        "birth_date": "01/01/1990",
        "custom_field__custom_tem_filhos": tem_filhos,
        "custom_field__custom_nome_do_conjuge": conjuge,
    }
    if agregado is not None:
        form["process_quantity_payload__mult_custom_nome_do_agregado"] = json.dumps(
            [{"custom_nome_do_agregado": nome} for nome in agregado]
        )
    response = client.post("/users/profile/personal", data=form, follow_redirects=False)
    assert response.status_code == 303
    assert "profile_error" not in response.headers["location"], response.headers["location"]


def _fields(factory, entity_id, member_id):
    with factory() as session:
        return dict(session.get(EntityMember, (entity_id, member_id)).profile_custom_fields or {})


def test_save_stays_in_session_entity_and_not_in_global_member(env):
    client, factory, _ = env
    _save(client, agregado=["Victor"], conjuge="Joao")

    one = _fields(factory, 1, 1)
    assert json.loads(one[AGREGADO_KEY]) == [{"custom_nome_do_agregado": "Victor"}]
    assert one["custom_nome_do_conjuge"] == "Joao"
    assert _fields(factory, 2, 1) == {}


def test_other_entity_and_other_user_do_not_see_the_data(env):
    client, factory, _ = env
    _save(client, agregado=["Victor"], conjuge="Joao")

    with factory() as session:
        assert get_user_personal_data(session, 1, selected_entity_id=2)["custom_fields"] == {}
        assert "custom_nome_do_conjuge" not in get_user_personal_data(session, 2, selected_entity_id=1)["custom_fields"]
        settings = [MEU_PERFIL_SETTING]
        own = _resolve_actor_menu_process_maps(session, 1, settings, ["meu_perfil"], 1)
        other_entity = _resolve_actor_menu_process_maps(session, 1, settings, ["meu_perfil"], 2)
        other_user = _resolve_actor_menu_process_maps(session, 2, settings, ["meu_perfil"], 1)
    assert own["menu_process_quantity_values_map"]["meu_perfil"]
    assert "meu_perfil" not in other_entity["menu_process_quantity_values_map"]
    assert "meu_perfil" not in other_user["menu_process_quantity_values_map"]


def test_save_in_second_entity_does_not_bring_first_entity_data(env):
    client, factory, state = env
    _save(client, agregado=["Victor"], conjuge="Joao")
    state["entity_id"] = 2
    _save(client, tem_filhos="NAO")

    assert AGREGADO_KEY not in _fields(factory, 2, 1)
    assert "custom_nome_do_conjuge" not in _fields(factory, 2, 1)
    assert json.loads(_fields(factory, 1, 1)[AGREGADO_KEY]) == [{"custom_nome_do_agregado": "Victor"}]


def test_hidden_agregado_is_deleted_on_save(env):
    client, factory, _ = env
    _save(client, agregado=["Victor", "Thiago"])
    _save(client, tem_filhos="NAO")

    assert AGREGADO_KEY not in _fields(factory, 1, 1)


def test_save_without_agregado_block_keeps_items(env):
    client, factory, _ = env
    _save(client, agregado=["Victor"])
    _save(client, tem_filhos="SIM", agregado=None)

    assert json.loads(_fields(factory, 1, 1)[AGREGADO_KEY]) == [{"custom_nome_do_agregado": "Victor"}]


def test_save_creates_missing_entity_row_with_empty_fields(env):
    client, factory, state = env
    with factory() as session:
        session.delete(session.get(EntityMember, (2, 1)))
        session.commit()
    state["entity_id"] = 2
    _save(client, tem_filhos="NAO")

    with factory() as session:
        row = session.query(EntityMember).filter_by(entity_id=2, legacy_member_id=1).one()
        assert "custom_nome_do_conjuge" not in (row.profile_custom_fields or {})


PROCESSO_SETTING = {
    "key": "formacao",
    "label": "Formacao",
    "process_field_options": [{"key": "custom_curso", "label": "Curso", "field_type": "text"}],
    "process_visible_fields": ["custom_curso"],
    "process_visible_field_rows": [{"field_key": "custom_curso"}],
}


def test_process_data_saves_only_in_session_entity(env, monkeypatch):
    from appgenesis.routes.profile.handlers import process_data

    client, factory, state = env
    monkeypatch.setattr(process_data, "SessionLocal", factory)
    monkeypatch.setattr(process_data, "_menu_action_denied_v1", lambda *args, **kwargs: False)
    monkeypatch.setattr(process_data, "get_current_user", lambda request, session: {"id": state["user_id"]})
    monkeypatch.setattr(process_data, "get_session_entity_id", lambda request: state["entity_id"])
    monkeypatch.setattr(process_data, "get_sidebar_menu_settings", lambda session, *a, **k: [PROCESSO_SETTING])

    response = client.post(
        "/users/profile/process-data",
        data={"menu_key": "formacao", "process_field__custom_curso": "Rhema"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "profile_error" not in response.headers["location"], response.headers["location"]

    assert _fields(factory, 1, 1)["process__formacao__custom_curso"] == "Rhema"
    assert _fields(factory, 2, 1) == {}
    assert _fields(factory, 1, 2) == {}


def test_meus_dados_save_keeps_contactos_admin_fields(env):
    # Departamento/Funcao/Estado sao do administrador (Contactos): gravar Meus dados nao os apaga.
    client, factory, _ = env
    with factory() as session:
        row = session.get(EntityMember, (1, 1))
        row.profile_custom_fields = {"contactos__departamento": "Louvor", "contactos__estado": "inativo"}
        session.commit()
    _save(client, conjuge="Joao")

    fields = _fields(factory, 1, 1)
    assert fields["contactos__departamento"] == "Louvor"
    assert fields["contactos__estado"] == "inativo"
    assert fields["custom_nome_do_conjuge"] == "Joao"
