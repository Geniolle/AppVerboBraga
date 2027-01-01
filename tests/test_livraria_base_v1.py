"""Livraria, etapa 1: o menu aparece a quem tem acesso e os outros recebem 403. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.app import create_app
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import (
    Base,
    BookstoreCashSession,
    BookstoreList,
    BookstoreProduct,
    BookstoreSale,
    Entity,
    EntityMember,
    EntityModuleEntitlement,
    EntityUser,
    Member,
    MemberEntity,
    SidebarMenuItem,
    SidebarMenuSetting,
    User,
)
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY
from appgenesis.modules.menus import MODULE_MENUS as ALL_MODULE_MENUS
from appgenesis.routes.profile import page_handler
from appgenesis.services import access_filter
from appgenesis.services.page import _resolve_sidebar_menu_context, resolve_visible_menu_keys_v1
from appgenesis.services.session import set_authenticated_session

bookstore_module = import_module("appgenesis.routes.bookstore.router")
_spec = spec_from_file_location(
    "setup_bookstore", Path(__file__).resolve().parents[1] / "scripts/modules/setup_bookstore.py")
setup_bookstore = module_from_spec(_spec)
_spec.loader.exec_module(setup_bookstore)

OWNER, IGREJA, OUTRA = 1, 2, 3
ADMIN, VENDEDOR, SEM_PERFIL, SEM_EXIBIR, DE_OUTRA = 1, 2, 3, 4, 5
MODULE_MENUS = {key: menu for key, menu in ALL_MODULE_MENUS.items() if menu.module_key == BOOKSTORE_MODULE_KEY}
MENUS = set(MODULE_MENUS)
FUNCTIONS = [
    {"key": "tudo", "status": "ativo", "authorization_profiles": [], "all_menus": True, "user_ids": [ADMIN, DE_OUTRA]},
    {"key": "venda", "status": "ativo", "authorization_profiles": ["p_pos"], "user_ids": [VENDEDOR]},
    {"key": "cega", "status": "ativo", "authorization_profiles": ["p_cego"], "user_ids": [SEM_EXIBIR]},
]
PROFILES = [
    {"key": "p_pos", "status": "ativo", "menu_origin": "livraria_pos", "authorization_level": "v2:exibir,criar"},
    {"key": "p_cego", "status": "ativo", "menu_origin": "livraria_pos", "authorization_level": "v2:criar"},
]


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _person(session, key, entity_id):
    email = f"u{key}@x.pt"
    session.add(Member(id=key, full_name=f"Pessoa {key}", primary_phone=f"91{key}", email=email))
    session.flush()
    session.add_all([
        MemberEntity(member_id=key, entity_id=entity_id, status="active"),
        User(id=key, member_id=key, login_email=email, password_hash="x", account_status="active"),
        EntityMember(entity_id=entity_id, id=key, legacy_member_id=key, full_name=f"Pessoa {key}"),
    ])
    session.flush()
    session.add(EntityUser(entity_id=entity_id, id=key, member_id=key, login_email=email, account_status="active"))
    session.flush()


@pytest.fixture()
def factory(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    event.listen(engine, "connect", lambda connection, _record: connection.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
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
        setup_bookstore.install(session)
        setup_bookstore.activate(session, 1001)
        session.commit()
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: FUNCTIONS)
    monkeypatch.setattr(
        access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: PROFILES)
    monkeypatch.setattr(bookstore_module.catalog, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.importing, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.book_search, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.book_scan, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.stock, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.pos, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.checkin, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.cash, "SessionLocal", make)
    monkeypatch.setattr(bookstore_module.reports, "SessionLocal", make)
    monkeypatch.setattr(page_handler, "SessionLocal", make)
    yield make
    engine.dispose()


@pytest.fixture()
def client(factory):
    app = create_app()

    @app.get("/test-login/{user_id}/{entity_id}")
    def login(request: Request, user_id: int, entity_id: int):
        with factory() as session:
            set_authenticated_session(request, session.get(User, user_id), "Teste")
        request.session["entity_id"] = entity_id
        return {}

    return TestClient(app, follow_redirects=False)


def _visible(factory, user_id, entity_id):
    with factory() as session:
        return resolve_visible_menu_keys_v1(session, user_id, f"u{user_id}@x.pt", entity_id) & MENUS


def _opens(client, user_id, entity_id):
    client.get(f"/test-login/{user_id}/{entity_id}")
    statuses = {key: client.get(menu.route).status_code for key, menu in MODULE_MENUS.items()}
    assert set(statuses.values()) <= {200, 403}
    return {key for key, code in statuses.items() if code == 200}


def _set_module(factory, **values):
    with factory() as session:
        row = session.scalars(select(EntityModuleEntitlement)).one()
        for name, value in values.items():
            setattr(row, name, value)
        session.commit()


# ###################################################################################
# (1) ACESSO: O MENU E O ECRA DIZEM SEMPRE O MESMO
# ###################################################################################
@pytest.mark.parametrize("user_id,entity_id,expected", [
    (ADMIN, IGREJA, MENUS),
    (VENDEDOR, IGREJA, {"livraria_pos"}),
    (SEM_PERFIL, IGREJA, set()),
    (SEM_EXIBIR, IGREJA, set()),
    (DE_OUTRA, OUTRA, set()),
])
def test_menu_e_ecra_so_para_quem_tem_modulo_e_perfil(client, factory, user_id, entity_id, expected):
    assert _visible(factory, user_id, entity_id) == expected
    assert _opens(client, user_id, entity_id) == expected


@pytest.mark.parametrize("values", [
    {"status": "inactive"},
    {"status": "suspended"},
    {"expires_at": datetime.now(timezone.utc) - timedelta(days=1)},
    {"starts_at": datetime.now(timezone.utc) + timedelta(days=1)},
])
def test_modulo_desligado_fecha_ate_a_quem_ve_tudo(client, factory, values):
    _set_module(factory, **values)
    assert _visible(factory, ADMIN, IGREJA) == set()
    assert _opens(client, ADMIN, IGREJA) == set()


def test_listas_de_menus_sem_os_modulos_inativos(factory):
    def listed(entity_id, scope):
        with factory() as session:
            context = _resolve_sidebar_menu_context(session, True, scope, entity_id)
            return {row["key"] for row in context["sidebar_menu_settings"]} & MENUS

    assert listed(IGREJA, "legado") == MENUS and listed(OUTRA, "legado") == set()
    # A Owner configura os menus das outras, mesmo sem o modulo ativo.
    assert listed(OWNER, "owner") == MENUS


def test_entidade_forjada_na_sessao_nao_abre(client):
    assert _opens(client, DE_OUTRA, IGREJA) == set()


def test_menu_desativado_em_definicoes_fecha_o_ecra(client, factory):
    with factory() as session:
        session.scalar(
            select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "livraria_caixa")).is_active = False
        session.commit()
    assert _visible(factory, ADMIN, IGREJA) == _opens(client, ADMIN, IGREJA) == MENUS - {"livraria_caixa"}


def test_sem_login_vai_para_a_entrada(client):
    response = client.get("/livraria/pos")
    assert response.status_code == 302 and response.headers["location"].startswith("/login")


def test_o_titulo_vem_do_nome_do_menu(client, factory):
    with factory() as session:
        session.scalar(
            select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "livraria_pos")).menu_label = "Balcão"
        session.commit()
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    assert "<h1>Balcão</h1>" in client.get("/livraria/pos").text


def test_endereco_com_menu_vai_para_o_ecra_do_modulo(client):
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    response = client.get("/users/new?menu=livraria_pos")
    assert response.status_code == 302 and response.headers["location"] == "/livraria/pos"


# ###################################################################################
# (2) INSTALACAO
# ###################################################################################
def test_instalar_de_novo_nao_repete_nem_desfaz(factory):
    with factory() as session:
        session.scalar(
            select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "livraria_pos")).menu_label = "Balcão"
        session.commit()
        assert setup_bookstore.install(session) == []
        session.commit()
        rows = {row["key"]: row for row in get_sidebar_menu_settings(session, IGREJA) if row["key"] in MENUS}
        assert set(rows) == MENUS
        assert {row["sidebar_section_key"] for row in rows.values()} == {"livraria"}
        assert rows["livraria_pos"]["label"] == "Balcão"
        assert all(row["module_route"] == MODULE_MENUS[key].route for key, row in rows.items())
        assert session.scalars(select(EntityModuleEntitlement)).one().status == "active"
        items = session.scalars(select(SidebarMenuItem)).all()
        assert {item.item_key: item.route_path for item in items} == {k: m.route for k, m in MODULE_MENUS.items()}
        admin = session.scalar(select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "administrativo"))
        keys = [section["key"] for section in json.loads(admin.menu_config)["sidebar_sections"]]
        assert keys.count("livraria") == 1


# ###################################################################################
# (3) TABELAS
# ###################################################################################
def _refused(session, *rows):
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add_all(rows)
        session.flush()


def _product(entity_id=IGREJA, number=1, **values):
    return BookstoreProduct(entity_id=entity_id, number=number, title="Livro", price=Decimal("10"), **values)


def _cash(entity_id=IGREJA, number=1):
    return BookstoreCashSession(
        entity_id=entity_id, number=number, opening_amount=0, opened_by_user_id=1, opened_by_name="Teste")


def _sale(cash_session_id, number, request_id, **values):
    return BookstoreSale(**{
        "entity_id": IGREJA, "number": number, "client_request_id": request_id, "cash_session_id": cash_session_id,
        "seller_user_id": 1, "seller_name": "Teste", "subtotal": Decimal("10"), "total": Decimal("10"), **values})


def test_a_base_de_dados_guarda_as_regras(factory):
    with factory() as session:
        author = BookstoreList(entity_id=OUTRA, kind="author", name="Autor")
        session.add_all([author, _product(isbn="9789000000001"), _product(number=2), _product(number=3), _cash()])
        session.flush()
        # Sem ISBN podem ser varios; o mesmo ISBN so uma vez por entidade.
        _refused(session, _product(number=4, isbn="9789000000001"))
        session.add(_product(OUTRA, isbn="9789000000001"))
        session.flush()
        # O autor e de outra entidade.
        _refused(session, _product(number=5, author_id=author.id))
        # Uma caixa aberta por entidade.
        _refused(session, _cash(number=2))
        cash_id = session.scalars(select(BookstoreCashSession.id)).one()
        session.add(_sale(cash_id, 1, "a"))
        session.flush()
        # O mesmo envio repetido, total errado e anulacao sem motivo.
        _refused(session, _sale(cash_id, 2, "a"))
        _refused(session, _sale(cash_id, 2, "b", total=Decimal("9")))
        _refused(session, _sale(cash_id, 2, "c", status="voided"))
