"""Rotas de gravacao: a entidade legado grava o que e seu e nunca um menu Default da Owner."""

from __future__ import annotations

import asyncio
import inspect
import json
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from appgenesis.menu_settings import create_sidebar_menu_setting, ensure_sidebar_menu_settings_defaults, get_sidebar_menu_settings
from appgenesis.models import Base, Entity, SidebarMenuSetting
from appgenesis.routes.profile.handlers import menu_subprocess, sidebar_sections
from appgenesis.routes.profile.process_settings import (
    additional_field_handlers,
    common,
    field_handlers,
    general_handlers,
    list_handlers,
    subsequent_field_handlers,
)
from appgenesis.routes.profile.router import router
from appgenesis.services import transport_requests
from appgenesis.services.process_settings.normalizers import _MENU_REQUEST_ENTITY_ID_V1, set_menu_request_entity_id_v1

LEGADO, OWNER = 1, 2
MODULES = (menu_subprocess, sidebar_sections, additional_field_handlers, common, field_handlers,
           general_handlers, list_handlers, subsequent_field_handlers)
FIELD = {"key": "custom_data", "field_type": "date", "label": "Data"}

# Nome, ordem, estado e regras do menu: num Default sao sempre da Owner.
MENU_ROUTES = {
    "/settings/menu/edit": {"menu_label": "Alterado"},
    "/settings/menu/move": {"direction": "down"},
    "/settings/menu/delete": {},
    "/settings/menu/menu-move": {"direction": "down"},
    "/settings/menu/menu-delete": {},
    "/settings/menu/session": {"menu_label": "Alterado", "section_key": "geral"},
    "/settings/menu/pending-rule": {},
    "/settings/menu/expiry-field": {"expiry_field_key": "custom_data"},
    "/settings/menu/unique-fields": {"unique_field_keys": ["custom_data"]},
    "/settings/menu/query-tab": {},
    "/settings/menu/list-actions": {"tab_keys": ["__geral__"], "actions": []},
    "/settings/menu/leader-blocks": {},
}
# Campos e listas: a entidade pode ter a sua copia local.
FIELD_ROUTES = {
    "/settings/menu/process-fields": {"visible_fields": ["custom_data"]},
    "/settings/menu/field-move": {"field_key": "custom_data", "direction": "up"},
    "/settings/menu/process-additional-fields": {},
    "/settings/menu/process-subsequent-fields": {},
    "/settings/menu/process-lists": {"process_list_label": ["Lista"], "process_list_items_csv": ["a,b"]},
}
# Nao recebem menu_key: criam na propria entidade, gravam a linha dela ou tem a sua verificacao de dono.
OTHER_ROUTES = {
    "/settings/menu/create", "/settings/menu/menu-save", "/settings/menu/dados-empresa-config",
    "/settings/menu/rotulos-subprocessos-config", "/settings/menu/sidebar-section-save",
    "/settings/menu/sidebar-section-move-one", "/settings/menu/sidebar-section-delete",
    "/settings/menu/sidebar-sections",
}


def _routes():
    return {route.path: route.endpoint for route in router.routes if route.path.startswith("/settings/menu/") and "POST" in route.methods}


@pytest.fixture()
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, future=True)
    everyone = ["owner", "legado"]
    with factory() as session:
        session.add(Entity(id=LEGADO, name="Legado", entity_number=1001, profile_scope="legado", is_active=True))
        session.add(Entity(id=OWNER, name="Owner", entity_number=1000, profile_scope="owner", is_active=True))
        sections = [{"key": "geral", "label": "Geral", "visibility_scopes": everyone}]
        for entity_id, key, config in (
            (OWNER, "administrativo", {"sidebar_sections": sections, "visibility_scopes": everyone}),
            (OWNER, "home", {"visibility_scopes": everyone, "display_order": 0}),
            (OWNER, "menu_default", {"visibility_scopes": everyone, "additional_fields": [FIELD], "display_order": 1}),
            (OWNER, "com_campos_locais", {"visibility_scopes": everyone, "additional_fields": [FIELD], "display_order": 2}),
            (LEGADO, "com_campos_locais", {"local_process_fields": True, "additional_fields": [FIELD]}),
            (LEGADO, "menu_da_legado", {"visibility_scopes": ["legado"], "additional_fields": [FIELD]}),
        ):
            session.add(SidebarMenuSetting(entity_id=entity_id, menu_key=key, menu_label=key,
                                           is_active=True, is_deleted=False, menu_config=json.dumps(config)))
        session.commit()
        ensure_sidebar_menu_settings_defaults(session)
        session.commit()

    active = {"entity": LEGADO}
    monkeypatch.setattr(transport_requests, "transport_enabled", lambda: False)
    for module in MODULES:
        for name, value in (
            ("SessionLocal", factory),
            ("get_current_user", lambda request, session: {"id": 7, "login_email": "x@example.invalid"}),
            ("get_session_entity_id", lambda request: active["entity"]),
            ("can_act_on_menu_v1", lambda *a, **k: True),
        ):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, value)

    def as_entity(entity_id):
        active["entity"] = entity_id
        set_menu_request_entity_id_v1(entity_id)

    token = set_menu_request_entity_id_v1(LEGADO)
    factory.as_entity = as_entity
    yield factory
    _MENU_REQUEST_ENTITY_ID_V1.reset(token)


def _rows(factory, entity_id):
    with factory() as session:
        rows = session.execute(select(SidebarMenuSetting).where(SidebarMenuSetting.entity_id == entity_id)).scalars()
        out = {}
        for row in rows:
            config = json.loads(row.menu_config or "{}")
            # Carimbo tecnico que so manda o browser recarregar a barra lateral.
            config.pop("sidebar_global_refresh_version", None)
            out[row.menu_key] = (row.menu_label, row.is_active, row.is_deleted, config)
        return out


def _post(path, headers=(), query=b"", **form):
    endpoint = _routes()[path]
    kwargs = {}
    for name, parameter in inspect.signature(endpoint).parameters.items():
        if name != "request" and parameter.default is not inspect.Parameter.empty:
            default = getattr(parameter.default, "default", parameter.default)
            factory = getattr(parameter.default, "default_factory", None)
            kwargs[name] = factory() if factory else (list(default) if isinstance(default, list) else default)
    kwargs = {name: ("" if repr(value) in {"PydanticUndefined", "Ellipsis"} else value) for name, value in kwargs.items()}
    unknown = set(form) - set(inspect.signature(endpoint).parameters)
    assert not unknown, (path, unknown)
    request = Request({"type": "http", "method": "POST", "path": path, "headers": list(headers), "query_string": query})
    result = endpoint(**{**kwargs, **form, "request": request})
    return asyncio.run(result) if inspect.iscoroutine(result) else result


def _error(response):
    return unquote_plus(response.headers.get("location", "")) if hasattr(response, "headers") else ""


def test_todas_as_rotas_de_gravacao_estao_classificadas():
    """Uma rota nova tem de dizer aqui de quem e a linha que grava."""
    assert set(_routes()) == set(MENU_ROUTES) | set(FIELD_ROUTES) | OTHER_ROUTES


@pytest.mark.parametrize("path", [*MENU_ROUTES, *FIELD_ROUTES])
def test_legado_nao_grava_menu_default(db, path):
    before = _rows(db, OWNER)
    response = _post(path, menu_key="menu_default", **{**MENU_ROUTES, **FIELD_ROUTES}[path])
    assert _rows(db, OWNER) == before
    assert "Default" in _error(response)


@pytest.mark.parametrize("path", [*MENU_ROUTES, *FIELD_ROUTES])
def test_campos_locais_nunca_chegam_a_linha_da_owner(db, path):
    before = _rows(db, OWNER)
    response = _post(path, menu_key="com_campos_locais", **{**MENU_ROUTES, **FIELD_ROUTES}[path])
    assert _rows(db, OWNER) == before
    assert ("Default" in _error(response)) == (path in MENU_ROUTES)


@pytest.mark.parametrize("path", [path for path in [*MENU_ROUTES, *FIELD_ROUTES] if "leader-blocks" not in path])
def test_legado_grava_o_menu_que_criou_sem_mexer_na_owner(db, path):
    before = _rows(db, OWNER)
    response = _post(path, menu_key="menu_da_legado", **{**MENU_ROUTES, **FIELD_ROUTES}[path])
    assert "Default" not in _error(response) and "outra entidade" not in _error(response)
    assert _rows(db, OWNER) == before


@pytest.mark.parametrize("path", [*MENU_ROUTES, *FIELD_ROUTES])
def test_owner_continua_a_gravar_os_menus_default(db, path):
    db.as_entity(OWNER)
    response = _post(path, menu_key="menu_default", **{**MENU_ROUTES, **FIELD_ROUTES}[path])
    assert "outra entidade" not in _error(response) and "criado pela entidade Owner" not in _error(response)


def test_owner_e_legado_gravam_mesmo(db):
    """As recusas nao passam por a rota deixar de gravar."""
    _post("/settings/menu/edit", menu_key="menu_da_legado", menu_label="Novo nome", menu_visibility_scope="legado")
    _post("/settings/menu/list-actions", menu_key="menu_da_legado", tab_keys=["__geral__"], actions=[])
    _post("/settings/menu/expiry-field", menu_key="menu_da_legado", expiry_field_key="custom_data")
    label, _active, _deleted, config = _rows(db, LEGADO)["menu_da_legado"]
    assert label == "Novo nome" and config["expiry_date_field"] == "custom_data" and config["list_actions_off"]
    db.as_entity(OWNER)
    _post("/settings/menu/edit", menu_key="menu_default", menu_label="Nome da Owner")
    # Com a copia local de outra entidade, estas regras davam erro por haver duas linhas com a mesma chave.
    _post("/settings/menu/list-actions", menu_key="com_campos_locais", tab_keys=["__geral__"], actions=[])
    rows = _rows(db, OWNER)
    assert rows["menu_default"][0] == "Nome da Owner"
    assert rows["com_campos_locais"][3]["list_actions_off"]


def test_legado_nao_grava_menu_de_outra_entidade(db):
    with db() as session:
        session.add(Entity(id=3, name="Outra", entity_number=1002, profile_scope="legado", is_active=True))
        session.commit()
    before = _rows(db, LEGADO)
    db.as_entity(3)
    assert "outra entidade" in _error(_post("/settings/menu/delete", menu_key="menu_da_legado"))
    assert _rows(db, LEGADO) == before


def test_legado_reordena_so_os_seus_menus(db):
    with db() as session:
        assert create_sidebar_menu_setting(session, LEGADO, "Segundo menu", "legado")[0]
    before = _rows(db, OWNER)
    def order():
        with db() as session:
            keys = [item["key"] for item in get_sidebar_menu_settings(session, LEGADO)]
        return [key for key in keys if key in {"menu_da_legado", "segundo_menu"}]
    first, second = order()
    _post("/settings/menu/menu-move", menu_key=second, direction="up")
    assert order() == [second, first]
    assert _rows(db, OWNER) == before


def test_criar_nao_reativa_um_menu_eliminado_da_owner(db):
    db.as_entity(OWNER)
    _post("/settings/menu/delete", menu_key="menu_default")
    before = _rows(db, OWNER)
    assert before["menu_default"][2] is True
    db.as_entity(LEGADO)
    with db() as session:
        ok, error, _key = create_sidebar_menu_setting(session, LEGADO, "menu_default")
    assert not ok and "reservado" in error
    assert _rows(db, OWNER) == before


def test_sessoes_em_lote_so_na_owner(db):
    form = dict(section_key=["geral"], section_label=["Trocado"], section_visibility_scope_mode=["all"], section_status=["ativo"])
    before = _rows(db, OWNER)
    assert "Owner" in _error(_post("/settings/menu/sidebar-sections", **form))
    assert _rows(db, OWNER) == before
    db.as_entity(OWNER)
    _post("/settings/menu/sidebar-sections", **form)
    assert _rows(db, OWNER)["administrativo"][3]["sidebar_sections"][0]["label"] == "Trocado"


def test_recusa_ajax_e_simulacao_respondem_json(db):
    path, form = "/settings/menu/process-fields", {"menu_key": "menu_default", "visible_fields": ["custom_data"]}
    response = _post(path, headers=[(b"x-requested-with", b"appgenesis-ajax-save")], **form)
    assert response.status_code == 403 and "Default" in json.loads(response.body)["error"]
    assert json.loads(_post(path, query=b"purge_preview=1", **form).body)["preview_failed"] is True
