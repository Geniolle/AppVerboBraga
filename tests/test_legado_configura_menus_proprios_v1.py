"""Campos de um menu: a entidade legado configura os seus; os de um menu Default sao so da Owner."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.menu_settings import can_configure_menu_fields_v1, get_sidebar_menu_settings
from appgenesis.models.entity import Entity
from appgenesis.models.sidebar_menu_setting import SidebarMenuSetting
from appgenesis.routes.profile.handlers.sidebar_sections import _sidebar_section_forbidden_message_v1

LEGADO, OWNER, OUTRA = 1, 2, 3
ROOT = Path(__file__).resolve().parents[1]


def _config(label, **extra):
    return json.dumps({"additional_fields": [{"key": "custom_x", "field_type": "text", "label": label}], **extra})


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Entity.__table__.create(engine)
    SidebarMenuSetting.__table__.create(engine)
    with Session(engine) as session:
        for entity_id, scope in ((LEGADO, "legado"), (OWNER, "owner"), (OUTRA, "legado")):
            session.add(Entity(id=entity_id, name=f"E{entity_id}", profile_scope=scope, is_active=True))
        for entity_id, key, config in (
            (OWNER, "sessoes", _config("Default")),
            (LEGADO, "sessoes", _config("Local", local_process_fields=True)),
            (OWNER, "meu_perfil", _config("Default")),
            (LEGADO, "meu_perfil", _config("Copia sem uso")),
            (LEGADO, "menu_da_igreja", _config("Proprio", visibility_scopes=["legado"])),
        ):
            session.add(SidebarMenuSetting(entity_id=entity_id, menu_key=key, menu_label=key, menu_config=config))
        session.commit()
        yield session


def _menu(db, entity_id, key):
    return next((item for item in get_sidebar_menu_settings(db, entity_id) if item["key"] == key), None)


def test_legado_configura_o_menu_que_criou_e_a_sua_configuracao_local(db):
    for key in ("menu_da_igreja", "sessoes"):
        assert can_configure_menu_fields_v1(_menu(db, LEGADO, key), LEGADO)
    # O menu continua a ser da Owner; so os campos sao da entidade.
    assert _menu(db, LEGADO, "sessoes")["owner_entity_id"] == OWNER


def test_legado_nao_configura_os_campos_default_da_owner(db):
    assert not can_configure_menu_fields_v1(_menu(db, LEGADO, "meu_perfil"), LEGADO)
    assert not can_configure_menu_fields_v1(_menu(db, OUTRA, "sessoes"), OUTRA)
    assert can_configure_menu_fields_v1(_menu(db, OWNER, "meu_perfil"), OWNER)
    assert not can_configure_menu_fields_v1(_menu(db, LEGADO, "sessoes"), None)


def test_menu_da_legado_fica_so_nela(db):
    assert _menu(db, OUTRA, "menu_da_igreja") is None
    assert _menu(db, OWNER, "menu_da_igreja") is None


def test_mensagens_explicam_a_regra():
    assert "Default" in _sidebar_section_forbidden_message_v1({}, "sistema")
    assert "entidade criadora" in _sidebar_section_forbidden_message_v1({"igreja": 1001}, "igreja")
    for path in [ROOT / "templates/new_user.html", *(ROOT / "appgenesis").rglob("*.py")]:
        assert "Apenas Owner" not in path.read_text(encoding="utf-8"), path
