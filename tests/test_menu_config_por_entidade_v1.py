# ###################################################################################
# (1) GRAVAR A CONFIGURACAO DE UM MENU NAO MEXE NA LINHA DE OUTRA ENTIDADE
# ###################################################################################
# Incidente 2026-12-15: a mesma menu_key em duas entidades; a leitura com LIMIT 1 apanhava a
# linha de uma e a gravacao por menu_key copiava-a por cima da linha da outra.
import json

from fastapi import Request
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, Entity, SidebarMenuSetting
from appgenesis.services.process_settings.additional_field_service import (
    update_sidebar_menu_additional_field_layout_v1,
)
from appgenesis.services.process_settings.field_service import update_sidebar_menu_process_fields
from appgenesis.services.process_settings.normalizers import (
    _MENU_REQUEST_ENTITY_ID_V1,
    menu_row_entity_id_v1,
    set_menu_request_entity_id_v1,
)

MENU_KEY = "processo_partilhado"
OWNER_ID = 2
IGREJA_ID = 1


def _field(key, label):
    return {"key": key, "label": label, "field_type": "text", "is_active": True}


def _session_factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[Entity.__table__, SidebarMenuSetting.__table__])
    SessionLocal = sessionmaker(bind=engine, future=True)
    with SessionLocal() as session:
        session.add(Entity(id=IGREJA_ID, name="Igreja", profile_scope="legado", is_active=True))
        session.add(Entity(id=OWNER_ID, name="Owner", profile_scope="owner", is_active=True))
        # Linha da igreja primeiro: o antigo LIMIT 1 apanhava-a.
        session.add(SidebarMenuSetting(
            entity_id=IGREJA_ID, menu_key=MENU_KEY, menu_label="Processo",
            menu_config=json.dumps({"additional_fields": [_field("custom_a", "A")]}),
        ))
        session.add(SidebarMenuSetting(
            entity_id=OWNER_ID, menu_key=MENU_KEY, menu_label="Processo",
            menu_config=json.dumps({"additional_fields": [_field("custom_a", "A"), _field("custom_b", "B")]}),
        ))
        session.commit()
    return SessionLocal


def _config(session, entity_id):
    return session.execute(
        text("SELECT menu_config FROM sidebar_menu_settings WHERE entity_id = :e AND menu_key = :k"),
        {"e": entity_id, "k": MENU_KEY},
    ).scalar_one()


def test_linha_servida_e_a_do_owner_default_mesmo_com_a_igreja_ativa():
    SessionLocal = _session_factory()
    token = set_menu_request_entity_id_v1(IGREJA_ID)
    try:
        with SessionLocal() as session:
            assert menu_row_entity_id_v1(session, MENU_KEY) == OWNER_ID
    finally:
        _MENU_REQUEST_ENTITY_ID_V1.reset(token)


def test_gravar_campos_e_layout_nao_copia_a_linha_de_outra_entidade():
    SessionLocal = _session_factory()
    with SessionLocal() as session:
        igreja_antes = _config(session, IGREJA_ID)

    token = set_menu_request_entity_id_v1(IGREJA_ID)
    try:
        with SessionLocal() as session:
            ok, error = update_sidebar_menu_process_fields(
                session, MENU_KEY, ["custom_a", "custom_b"], ["", ""]
            )
            assert (ok, error) == (True, "")
            # custom_b so existe na linha do owner: com a linha errada dava "Campo não encontrado."
            ok, error = update_sidebar_menu_additional_field_layout_v1(
                session, MENU_KEY, "custom_b", {"occupation": "padrao"}
            )
            assert (ok, error) == (True, "")
    finally:
        _MENU_REQUEST_ENTITY_ID_V1.reset(token)

    with SessionLocal() as session:
        assert _config(session, IGREJA_ID) == igreja_antes
        owner_keys = [f["key"] for f in json.loads(_config(session, OWNER_ID))["additional_fields"]]
        assert owner_keys == ["custom_a", "custom_b"]


def test_menu_so_da_entidade_grava_na_linha_dela():
    SessionLocal = _session_factory()
    with SessionLocal() as session:
        session.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :c WHERE entity_id = :e"),
            {"c": json.dumps({"visibility_scopes": ["legado"], "additional_fields": [_field("custom_a", "A")]}), "e": OWNER_ID},
        )
        session.commit()
        owner_antes = _config(session, OWNER_ID)

    token = set_menu_request_entity_id_v1(IGREJA_ID)
    try:
        with SessionLocal() as session:
            assert menu_row_entity_id_v1(session, MENU_KEY) == IGREJA_ID
            ok, _ = update_sidebar_menu_process_fields(session, MENU_KEY, ["custom_a"], [""])
            assert ok is True
    finally:
        _MENU_REQUEST_ENTITY_ID_V1.reset(token)

    with SessionLocal() as session:
        assert _config(session, OWNER_ID) == owner_antes


def test_middleware_passa_a_entidade_da_sessao_ao_handler_sincrono():
    from fastapi.testclient import TestClient

    from appgenesis.app import create_app

    app = create_app()
    seen = {}

    @app.get("/_teste_entidade_menu")
    def _handler(request: Request):  # sincrono: corre na threadpool
        request.session["entity_id"] = 7
        seen["ultimo"] = _MENU_REQUEST_ENTITY_ID_V1.get()
        return {"ok": True}

    with TestClient(app) as client:
        client.get("/_teste_entidade_menu")
        client.get("/_teste_entidade_menu")
    # 1.o pedido sem entidade na sessao; o 2.o ja leva a do cookie.
    assert seen["ultimo"] == 7
