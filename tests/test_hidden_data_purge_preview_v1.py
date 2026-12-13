"""Simulacao da limpeza ao gravar a configuracao: devolve contagens e nao grava nada."""

from __future__ import annotations

import json
from unittest.mock import patch

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

import appgenesis.routes.profile.process_settings.subsequent_field_handlers as handlers_module
import appgenesis.services.process_settings.hidden_data_purge as purge_module
from appgenesis.models import Base, Entity, EntityMember, SidebarMenuSetting

MENU_KEY = "processo_teste_limpeza"


def _factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    # pysqlite: transacoes e savepoints reais (receita da documentacao do SQLAlchemy), como no Postgres.
    @event.listens_for(engine, "connect")
    def _no_pysqlite_begin(dbapi_connection, _record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _emit_begin(connection):
        connection.exec_driver_sql("BEGIN")

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, future=True)
    with factory() as db:
        db.add(Entity(id=1, name="E1"))
        db.add(SidebarMenuSetting(entity_id=1, menu_key=MENU_KEY, menu_label=MENU_KEY,
                                  menu_config=json.dumps({"subsequent_fields": []})))
        db.add(EntityMember(entity_id=1, id=1, legacy_member_id=1, full_name="P",
                            profile_custom_fields={f"process__{MENU_KEY}__custom_velho": "x"}))
        db.commit()
    return factory


def _call(factory, query_string: bytes):
    request = Request({"type": "http", "method": "POST", "path": "/settings/menu/process-subsequent-fields",
                       "headers": [], "query_string": query_string})
    setting = {"key": MENU_KEY, "process_visible_fields": ["custom_novo"],
               "process_additional_fields": [{"key": "custom_novo", "field_type": "text"}]}
    with patch.object(handlers_module, "SessionLocal", factory), \
            patch.object(handlers_module, "get_current_user", return_value={"id": 1}), \
            patch.object(handlers_module, "can_act_on_menu_v1", return_value=True), \
            patch.object(handlers_module, "get_session_entity_id", return_value=1), \
            patch.object(purge_module, "_menu_setting", return_value=setting):
        return handlers_module.edit_sidebar_menu_process_subsequent_fields_handler(
            request=request, menu_key=MENU_KEY, subsequent_field_key=[""], subsequent_trigger_field=["custom_novo"],
            subsequent_field=["custom_outro"], subsequent_operator=["equals"], subsequent_trigger_value=["Sim"],
            subsequent_target_type=["field"], subsequent_effect=["show"], subsequent_show_lock=["0"], redirect_menu="administrativo",
            redirect_target="#settings-menu-edit-card", return_url="",
        )


def _state(factory):
    with factory() as db:
        config = json.loads(db.query(SidebarMenuSetting).one().menu_config)
        fields = db.get(EntityMember, (1, 1)).profile_custom_fields
    return config["subsequent_fields"], fields


def test_preview_counts_and_keeps_everything():
    factory = _factory()

    response = _call(factory, b"purge_preview=1")

    assert json.loads(response.body) == {"affected_people": 1, "affected_records": 0}
    rules, fields = _state(factory)
    assert rules == []
    assert fields == {f"process__{MENU_KEY}__custom_velho": "x"}


def test_real_save_purges_hidden_data():
    factory = _factory()

    response = _call(factory, b"")

    assert response.status_code == 303
    rules, fields = _state(factory)
    assert len(rules) == 1
    assert fields == {}
