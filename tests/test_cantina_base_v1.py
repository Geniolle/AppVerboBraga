"""Cantina: acesso, instalacao e ecras. docs/specs/cantina-pos-v1.md"""

from __future__ import annotations

import os
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, CanteenList, Entity, EntityModuleEntitlement, SidebarMenuSetting
from appgenesis.modules.menus import CANTEEN_MODULE_KEY, MODULE_MENUS
from appgenesis.routes.profile import page_handler
from appgenesis.services import access_filter
from appgenesis.services.entity_module_toggles import ModuleToggleError, _antes_de_desligar_v1

from test_livraria_base_v1 import (  # noqa: F401 - client e fixture
    ADMIN, DE_OUTRA, IGREJA, OUTRA, OWNER, SEM_EXIBIR, SEM_PERFIL, VENDEDOR, _person, client,
)

canteen_router = import_module("appgenesis.routes.canteen.router")
_spec = spec_from_file_location(
    "setup_canteen", Path(__file__).resolve().parents[1] / "scripts/modules/setup_canteen.py")
setup_canteen = module_from_spec(_spec)
_spec.loader.exec_module(setup_canteen)

MENUS = {key: menu for key, menu in MODULE_MENUS.items() if menu.module_key == CANTEEN_MODULE_KEY}
FUNCTIONS = [
    {"key": "tudo", "status": "ativo", "authorization_profiles": [], "all_menus": True, "user_ids": [ADMIN, DE_OUTRA]},
    {"key": "venda", "status": "ativo", "authorization_profiles": ["p_pos"], "user_ids": [VENDEDOR]},
    {"key": "cega", "status": "ativo", "authorization_profiles": ["p_cego"], "user_ids": [SEM_EXIBIR]},
]
PROFILES = [
    {"key": "p_pos", "status": "ativo", "menu_origin": "cantina_pos", "authorization_level": "v2:exibir,criar"},
    {"key": "p_cego", "status": "ativo", "menu_origin": "cantina_pos", "authorization_level": "v2:criar"},
]


def _engine():
    """SQLite em memoria. No CI, CANTINA_TEST_DATABASE_URL corre os mesmos testes em Postgres.

    Apaga tudo o que a base tem: so aceita uma cujo nome acaba em _teste.
    """
    url = os.environ.get("CANTINA_TEST_DATABASE_URL")
    if not url:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        event.listen(engine, "connect", lambda connection, _record: connection.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(engine)
        return engine
    engine = create_engine(url)
    assert engine.url.database.endswith("_teste"), "A base de dados dos testes tem de acabar em _teste."
    Base.metadata.create_all(engine)
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return engine


@pytest.fixture()
def factory(monkeypatch):
    engine = _engine()
    make = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
    with make() as session:
        session.add_all([
            Entity(id=OWNER, name="Owner", entity_number=1000, profile_scope="owner", is_active=True),
            Entity(id=IGREJA, name="Igreja", entity_number=1001, profile_scope="legado", is_active=True),
            Entity(id=OUTRA, name="Outra", entity_number=1002, profile_scope="legado", is_active=True),
        ])
        session.flush()
        for key in (ADMIN, VENDEDOR, SEM_PERFIL, SEM_EXIBIR):
            _person(session, key, IGREJA)
        _person(session, DE_OUTRA, OUTRA)
        setup_canteen.install(session)
        setup_canteen.activate(session, 1001)
        session.commit()
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: FUNCTIONS)
    monkeypatch.setattr(
        access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: PROFILES)
    for name in ("catalog", "importing", "stock", "invoices", "pos", "cash", "reports"):
        monkeypatch.setattr(getattr(canteen_router, name), "SessionLocal", make)
    monkeypatch.setattr(page_handler, "SessionLocal", make)
    yield make
    engine.dispose()


def enter(client, user_id=ADMIN, entity_id=IGREJA):
    client.get(f"/test-login/{user_id}/{entity_id}")
    return client


def _opens(client, user_id, entity_id):
    enter(client, user_id, entity_id)
    statuses = {key: client.get(menu.route).status_code for key, menu in MENUS.items()}
    assert set(statuses.values()) <= {200, 403}
    return {key for key, code in statuses.items() if code == 200}


# ###################################################################################
# (1) ACESSO
# ###################################################################################
@pytest.mark.parametrize("user_id,entity_id,expected", [
    (ADMIN, IGREJA, set(MENUS)),
    (VENDEDOR, IGREJA, {"cantina_pos"}),
    (SEM_PERFIL, IGREJA, set()),
    (SEM_EXIBIR, IGREJA, set()),
    (DE_OUTRA, OUTRA, set()),
    (DE_OUTRA, IGREJA, set()),
])
def test_so_entra_quem_tem_modulo_e_perfil(client, user_id, entity_id, expected):
    assert _opens(client, user_id, entity_id) == expected


def test_modulo_desligado_fecha_ate_a_quem_ve_tudo(client, factory):
    with factory() as session:
        session.scalars(select(EntityModuleEntitlement)).one().status = "inactive"
        session.commit()
    assert _opens(client, ADMIN, IGREJA) == set()
    assert client.get("/cantina/pos/estado").status_code == 403


def test_ativar_a_cantina_nao_abre_a_livraria(client, factory, monkeypatch):
    monkeypatch.setattr(import_module("appgenesis.routes.bookstore.pos"), "SessionLocal", factory)
    assert client.get("/cantina/pos").status_code == 302
    enter(client)
    assert client.get("/livraria/pos").status_code == 403


# ###################################################################################
# (2) INSTALACAO
# ###################################################################################
def test_instalar_de_novo_nao_repete_nem_desfaz(factory):
    with factory() as session:
        session.scalar(
            select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "cantina_pos")).menu_label = "Balcão"
        session.scalars(select(CanteenList)).first().name = "Outro motivo"
        session.commit()
        before = len(session.scalars(select(CanteenList)).all())
        assert setup_canteen.install(session) == []
        setup_canteen.activate(session, 1001)
        session.commit()
        assert len(session.scalars(select(CanteenList)).all()) == before == len(setup_canteen.GIFT_REASONS)
        assert session.scalar(
            select(SidebarMenuSetting.menu_label).where(SidebarMenuSetting.menu_key == "cantina_pos")) == "Balcão"


# ###################################################################################
# (3) TODOS OS SEPARADORES ABREM, VAZIOS
# ###################################################################################
@pytest.mark.parametrize("url", [
    *(f"/cantina/catalogo?tab={tab}" for tab in ("artigos", "menus", "categorias", "marcas", "grupos", "fornecedores", "motivos")),
    "/cantina/catalogo/importar",
    *(f"/cantina/compras?tab={tab}" for tab in ("compras", "inventario", "movimentos")),
    *(f"/cantina/caixa?tab={tab}" for tab in ("caixas", "entregas", "formas", "definicoes")),
    *(f"/cantina/relatorios?tab={tab}" for tab in ("vendas", "artigos", "ofertas", "clientes", "stock", "dividas")),
    *(f"/cantina/relatorios/excel?tab={tab}" for tab in ("vendas", "artigos", "ofertas", "clientes", "stock", "dividas")),
])
def test_separadores_abrem(client, factory, url):
    response = enter(client).get(url)
    assert response.status_code == 200, response.text[:400]
    if "excel" not in url:
        assert not [word for word in ("livro", "Livro", "Verbo Shop", "AppVerboShop") if f" {word}" in response.text]


def test_nao_se_desliga_com_a_caixa_aberta(client, factory):
    enter(client, VENDEDOR)
    assert client.post(
        "/cantina/pos/abrir", json={"amount": 0}, headers={"Origin": "http://testserver"}).status_code == 200
    with factory() as session, pytest.raises(ModuleToggleError, match="A Cantina tem a caixa aberta"):
        _antes_de_desligar_v1(session, IGREJA, CANTEEN_MODULE_KEY)
