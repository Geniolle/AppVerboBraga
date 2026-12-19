"""Transportes de configuracao (fase 1): numeracao, request atual, registo automatico e bloqueio."""

import json

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from appgenesis.models import (
    Base,
    Department,
    Entity,
    EntityMenuData,
    Role,
    SidebarMenuSetting,
    TransportCurrentRequest,
    TransportRequest,
    TransportRequestObject,
)
from appgenesis.models.support import SupportTicketCounter
from appgenesis.services import transport_requests as transports
from appgenesis.services.process_tabs import ProcessTabConfig

USERS = {
    1: {"id": 1, "full_name": "Admin Teste", "login_email": "admin@teste.invalid"},
    2: {"id": 2, "full_name": "Lider Teste", "login_email": "lider@teste.invalid"},
}

# O decorador le SessionLocal e get_current_user dos globais do handler (este modulo).
SessionLocal = None
_ACTIVE_USER = {"id": 1}


def get_current_user(request, session):
    return USERS[_ACTIVE_USER["id"]]


@pytest.fixture
def db(monkeypatch):
    global SessionLocal
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine,
        tables=[
            Entity.__table__,
            SidebarMenuSetting.__table__,
            EntityMenuData.__table__,
            Department.__table__,
            Role.__table__,
            SupportTicketCounter.__table__,
            TransportRequest.__table__,
            TransportRequestObject.__table__,
            TransportCurrentRequest.__table__,
        ],
    )
    SessionLocal = sessionmaker(bind=engine, future=True)
    with SessionLocal() as session:
        session.add(Entity(id=1, entity_number=1000, name="Owner", profile_scope="owner"))
        session.add(
            SidebarMenuSetting(entity_id=1, menu_key="app_reporte", menu_label="Reporte", menu_config=json.dumps({"a": 1}))
        )
        session.commit()
    monkeypatch.setenv("APP_ENVIRONMENT", "staging")
    _ACTIVE_USER["id"] = 1
    yield SessionLocal


def _request(*, ajax=False, entity_id=1):
    headers = [(b"referer", b"http://testserver/users/new?menu=sessoes&settings_edit_key=app_reporte#x")]
    if ajax:
        headers.append((b"x-requested-with", b"appgenesis-ajax-save"))
    return Request({"type": "http", "method": "POST", "path": "/x", "headers": headers, "session": {"entity_id": entity_id}})


def _menu_config(entity_id=1):
    with SessionLocal() as session:
        return json.loads(
            session.execute(
                select(SidebarMenuSetting.menu_config).where(
                    SidebarMenuSetting.entity_id == entity_id
                )
            ).scalar_one()
        )


@transports.track_config_transport_v1
def save_menu_handler(request, value):
    with SessionLocal() as session:
        row = session.execute(select(SidebarMenuSetting)).scalar_one()
        row.menu_config = json.dumps({"a": value})
        session.commit()
    return "gravado"


@transports.track_config_transport_v1(local_entity_menu_param="menu_key")
def save_entity_local_menu_handler(request, menu_key, value):
    entity_id = request.session["entity_id"]
    with SessionLocal() as session:
        row = session.execute(
            select(SidebarMenuSetting).where(
                SidebarMenuSetting.entity_id == entity_id,
                SidebarMenuSetting.menu_key == menu_key,
            )
        ).scalar_one()
        row.menu_config = json.dumps({"a": value, "visibility_scopes": ["legado"]})
        session.commit()
    return "gravado"


def _create(user_id, description="Badge Status incidente"):
    with SessionLocal() as session:
        transport = transports.create_request(session, entity_id=1, user=USERS[user_id], description=description)
        session.commit()
        return transport.id, transport.code


def test_desligado_sem_app_environment_grava_livre(db, monkeypatch):
    monkeypatch.delenv("APP_ENVIRONMENT")
    assert transports.transport_enabled() is False
    assert save_menu_handler(request=_request(), value=2) == "gravado"
    assert _menu_config() == {"a": 2}


def test_numeracao_por_ambiente_nunca_reutiliza(db, monkeypatch):
    first_id, first = _create(1)
    _second_id, second = _create(1, "Outra")
    assert (first, second) == ("STGK000001", "STGK000002")
    with SessionLocal() as session:
        transports.delete_request(session, request_id=first_id, user_id=1, entity_id=1)
        session.commit()
    assert _create(1, "Depois de eliminar")[1] == "STGK000003"
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    assert _create(1, "Em producao")[1] == "PRDK000001"


def test_descricao_obrigatoria(db):
    with SessionLocal() as session, pytest.raises(transports.TransportError):
        transports.create_request(session, entity_id=1, user=USERS[1], description="   ")


def test_sem_request_atual_bloqueia_a_gravacao(db):
    response = save_menu_handler(request=_request(), value=2)
    assert response.status_code == 303
    assert "error=" in response.headers["location"]
    assert response.headers["location"].startswith("/users/new?menu=sessoes")
    assert _menu_config() == {"a": 1}
    ajax = save_menu_handler(request=_request(ajax=True), value=2)
    assert ajax.status_code == 409


def test_menu_proprio_da_entidade_grava_sem_request_de_transporte(db):
    with SessionLocal() as session:
        session.add(Entity(id=2, entity_number=1001, name="Entidade local", profile_scope="legado"))
        session.add(
            SidebarMenuSetting(
                entity_id=2,
                menu_key="menu_local",
                menu_label="Menu local",
                menu_config=json.dumps({"a": 1, "visibility_scopes": ["legado"]}),
            )
        )
        session.commit()

    response = save_entity_local_menu_handler(
        request=_request(entity_id=2), menu_key="menu_local", value=2
    )

    assert response == "gravado"
    with SessionLocal() as session:
        saved = session.execute(
            select(SidebarMenuSetting.menu_config).where(
                SidebarMenuSetting.entity_id == 2,
                SidebarMenuSetting.menu_key == "menu_local",
            )
        ).scalar_one()
        assert json.loads(saved)["a"] == 2
        assert session.execute(select(TransportRequestObject)).scalars().all() == []


def test_menu_default_partilhado_continua_a_exigir_request(db):
    with SessionLocal() as session:
        session.add(Entity(id=2, entity_number=1001, name="Entidade local", profile_scope="legado"))
        session.add(
            SidebarMenuSetting(
                entity_id=2,
                menu_key="app_reporte",
                menu_label="Reporte local",
                menu_config=json.dumps({"a": 1, "visibility_scopes": ["legado"]}),
            )
        )
        session.commit()

    response = save_entity_local_menu_handler(
        request=_request(entity_id=2), menu_key="app_reporte", value=2
    )

    assert response.status_code == 303
    assert "error=" in response.headers["location"]
    assert _menu_config() == {"a": 1}


def test_gravacao_cai_na_request_atual(db):
    request_id, _code = _create(1)
    assert save_menu_handler(request=_request(), value=2) == "gravado"
    assert save_menu_handler(request=_request(), value=3) == "gravado"
    with SessionLocal() as session:
        items = session.execute(select(TransportRequestObject)).scalars().all()
        assert [(i.request_id, i.object_type, i.object_key, i.owner_entity_number, i.change_count) for i in items] == [
            (request_id, "menu", "app_reporte", 1000, 2)
        ]


def test_gravacao_sem_alteracao_nao_regista_objeto(db):
    _create(1)
    save_menu_handler(request=_request(), value=1)
    with SessionLocal() as session:
        assert session.execute(select(TransportRequestObject)).first() is None


def test_carimbo_refresh_version_nao_conta_como_alteracao():
    before = {"sidebar_menu_settings": {(1,): {"id": 1, "menu_config": json.dumps({"a": 1, "sidebar_global_refresh_version": "1"})}}}
    after = {"sidebar_menu_settings": {(1,): {"id": 1, "menu_config": json.dumps({"a": 1, "sidebar_global_refresh_version": "2"})}}}
    assert transports.diff_snapshots(before, after) == {}


def test_objeto_preso_noutra_request_desfaz_a_gravacao(db):
    _create(1)
    save_menu_handler(request=_request(), value=2)
    _ACTIVE_USER["id"] = 2
    _create(2, "Request do lider")
    response = save_menu_handler(request=_request(), value=9)
    assert response.status_code == 303
    assert "STGK000001" in response.headers["location"].replace("%20", " ") or "STGK000001" in response.headers["location"]
    assert _menu_config() == {"a": 2}


def test_liberar_captura_versao_final_e_solta_o_objeto(db):
    request_id, code = _create(1)
    save_menu_handler(request=_request(), value=5)
    with SessionLocal() as session:
        with pytest.raises(transports.TransportError):
            transports.release_request(session, request_id=request_id, user=USERS[1], entity_id=1, can_release=False)
        transport = transports.release_request(session, request_id=request_id, user=USERS[1], entity_id=1, can_release=True)
        session.commit()
        assert transport.status == "liberada"
        item = session.execute(select(TransportRequestObject)).scalar_one()
        payload = json.loads(item.payload)
        assert payload["object_key"] == "app_reporte"
        assert json.loads(payload["rows"][0]["menu_config"]) == {"a": 5}
        assert transports.get_current_request(session, user_id=1, entity_id=1) is None
    # Depois de liberada, outro utilizador ja pode gravar o mesmo menu.
    _ACTIVE_USER["id"] = 2
    _create(2, "Seguinte")
    assert save_menu_handler(request=_request(), value=7) == "gravado"


def test_request_de_outro_utilizador_nao_pode_ser_atual(db):
    request_id, _ = _create(1)
    with SessionLocal() as session, pytest.raises(transports.TransportError):
        transports.set_current_request(session, user_id=2, request_id=request_id, entity_id=1)


def test_retirar_objeto_da_request(db):
    request_id, _ = _create(1)
    save_menu_handler(request=_request(), value=2)
    with SessionLocal() as session:
        item = session.execute(select(TransportRequestObject)).scalar_one()
        transports.remove_request_object(session, request_id=request_id, object_id=item.id, user_id=1, entity_id=1)
        session.commit()
        assert session.execute(select(TransportRequestObject)).first() is None


def test_aba_transportes_so_com_ambiente(db, monkeypatch):
    from appgenesis.services import process_tabs

    settings = [
        {
            "key": "administrativo",
            "process_additional_fields": [
                {"key": "custom_utilizador", "label": "Utilizador", "field_type": "header"},
                {"key": "custom_transportes", "label": "Transportes", "field_type": "header"},
            ],
        }
    ]
    assert [t.key for t in process_tabs._resolve_administrativo_tabs_v1(settings)] == ["utilizador", "transportes"]
    monkeypatch.delenv("APP_ENVIRONMENT")
    assert [t.key for t in process_tabs._resolve_administrativo_tabs_v1(settings)] == ["utilizador"]
    assert isinstance(process_tabs._resolve_administrativo_tabs_v1(settings)[0], ProcessTabConfig)


def test_rotas_de_configuracao_estao_ligadas_aos_transportes():
    import inspect

    from appgenesis.routes.profile.router import router

    config_paths = {
        "/settings/menu/process-fields",
        "/settings/menu/process-additional-fields",
        "/settings/menu/process-subsequent-fields",
        "/settings/menu/process-lists",
        "/settings/menu/edit",
        "/settings/menu/create",
        "/settings/menu/sidebar-section-save",
        "/users/departments/save",
    }
    # Autorizacoes sao de cada ambiente: gravam sem request.
    untracked_paths = {"/users/functions/save", "/users/profile/auth-profile-save"}
    tracked = set()
    for route in router.routes:
        if getattr(route, "path", "") in config_paths | untracked_paths:
            chain, found = route.endpoint, False
            while chain is not None:
                found = found or bool(getattr(chain, "transport_tracked_v1", False))
                chain = getattr(chain, "__wrapped__", None)
            if found:
                tracked.add(route.path)
    assert tracked == config_paths
    assert inspect.isfunction(transports.track_config_transport_v1)
