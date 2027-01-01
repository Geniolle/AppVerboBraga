"""Mercadorias, etapa 1: acesso, instalacao e regras das tabelas. docs/specs/mercadorias-v1.md"""

from __future__ import annotations

from datetime import date, datetime
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config
from appgenesis.admin_subprocesses.repositories.departments_repository import DepartmentsAdminRepository
from appgenesis.models import (
    Department, Entity, EntityModuleEntitlement, SidebarMenuSetting, SuppliesDocument, SuppliesList, SuppliesMovement,
    SuppliesProduct, SuppliesSettings,
)
from appgenesis.modules.menus import MODULE_MENUS, SUPPLIES_MODULE_KEY
from appgenesis.modules.supplies.defaults import DEFAULT_LISTS
from appgenesis.routes.profile.handlers.admin_lists import _departments_delete_message_v1
from appgenesis.services import access_filter
from appgenesis.services.entity_module_toggles import save_entity_module_toggles_v1

from test_cantina_base_v1 import _engine
from test_livraria_base_v1 import (  # noqa: F401 - client e fixture
    ADMIN, DE_OUTRA, IGREJA, OUTRA, OWNER, SEM_EXIBIR, SEM_PERFIL, VENDEDOR, _person, client,
)

supplies_router = import_module("appgenesis.routes.supplies.router")
_spec = spec_from_file_location(
    "setup_supplies", Path(__file__).resolve().parents[1] / "scripts/modules/setup_supplies.py")
setup_supplies = module_from_spec(_spec)
_spec.loader.exec_module(setup_supplies)

MENUS = {key: menu for key, menu in MODULE_MENUS.items() if menu.module_key == SUPPLIES_MODULE_KEY}
FUNCTIONS = [
    {"key": "tudo", "status": "ativo", "authorization_profiles": [], "all_menus": True, "user_ids": [ADMIN, DE_OUTRA]},
    {"key": "regista", "status": "ativo", "authorization_profiles": ["p_mov"], "user_ids": [VENDEDOR]},
    {"key": "cega", "status": "ativo", "authorization_profiles": ["p_cego"], "user_ids": [SEM_EXIBIR]},
]
PROFILES = [
    {"key": "p_mov", "status": "ativo", "menu_origin": "mercadorias_movimentos", "authorization_level": "v2:exibir,criar"},
    {"key": "p_cego", "status": "ativo", "menu_origin": "mercadorias_movimentos", "authorization_level": "v2:criar"},
]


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
        setup_supplies.install(session)
        setup_supplies.activate(session, 1001)
        session.commit()
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: FUNCTIONS)
    monkeypatch.setattr(
        access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: PROFILES)
    for screen in (supplies_router.products, supplies_router.movements, supplies_router.reports):
        monkeypatch.setattr(screen, "SessionLocal", make)
    yield make
    engine.dispose()


def _opens(client, user_id, entity_id):
    client.get(f"/test-login/{user_id}/{entity_id}")
    statuses = {key: client.get(menu.route).status_code for key, menu in MENUS.items()}
    assert set(statuses.values()) <= {200, 403}
    return {key for key, code in statuses.items() if code == 200}


def _list_id(session, kind, entity_id=IGREJA):
    return session.scalars(
        select(SuppliesList.id).where(SuppliesList.entity_id == entity_id, SuppliesList.kind == kind)).first()


def _product(session, number=1, name_key="arroz 1 kg", **values):
    values = {"entity_id": IGREJA, "category_id": _list_id(session, "category"), **values}
    product = SuppliesProduct(number=number, name=name_key, name_key=name_key, **values)
    session.add(product)
    session.flush()
    return product


def _document(session, kind, number=1, **values):
    document = SuppliesDocument(**{
        "entity_id": IGREJA, "number": number, "kind": kind, "occurred_on": date(2027, 1, 1),
        "request_key": f"pedido-{number}", "created_by_user_id": ADMIN, "created_by_name": "Pessoa 1", **values,
    })
    session.add(document)
    session.flush()
    return document


def _department(session, entity_id=IGREJA):
    department = Department(entity_id=entity_id, name="Diaconato", is_active=False)
    session.add(department)
    session.flush()
    return department


# ###################################################################################
# (1) ACESSO
# ###################################################################################
@pytest.mark.parametrize("user_id,entity_id,expected", [
    (ADMIN, IGREJA, set(MENUS)),
    (VENDEDOR, IGREJA, {"mercadorias_movimentos"}),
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


def test_sem_login_vai_para_a_entrada(client):
    for menu in MENUS.values():
        response = client.get(menu.route)
        assert response.status_code == 302 and response.headers["location"].startswith("/login")


# ###################################################################################
# (2) INSTALACAO
# ###################################################################################
def _names(session, entity_id, kind):
    return set(session.scalars(
        select(SuppliesList.name).where(SuppliesList.entity_id == entity_id, SuppliesList.kind == kind)))


def test_instalar_de_novo_nao_repete_nem_desfaz(factory):
    with factory() as session:
        label = select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "mercadorias_produtos")
        session.scalar(label).menu_label = "Despensa"
        session.scalars(select(SuppliesList).where(SuppliesList.kind == "category")).first().name = "Alimentos"
        session.get(SuppliesSettings, IGREJA).expiry_warning_days = 15
        session.commit()
        before = _names(session, IGREJA, "category")
        assert setup_supplies.install(session) == []
        setup_supplies.activate(session, 1001)
        session.commit()
        assert session.scalar(label).menu_label == "Despensa"
        assert _names(session, IGREJA, "category") == before and "Alimentos" in before
        assert session.get(SuppliesSettings, IGREJA).expiry_warning_days == 15


def test_ligar_em_processos_adicionais_tambem_cria_as_listas(factory):
    """O interruptor da entidade e o script dao o mesmo ponto de partida."""
    with factory() as session:
        assert session.get(SuppliesSettings, OUTRA) is None
        save_entity_module_toggles_v1(session, OUTRA, {SUPPLIES_MODULE_KEY}, user_id=None)
        session.commit()
        assert session.get(SuppliesSettings, OUTRA).expiry_warning_days == 30
        for entity_id in (IGREJA, OUTRA):
            for kind, names in DEFAULT_LISTS.items():
                assert _names(session, entity_id, kind) == set(names)


# ###################################################################################
# (3) O QUE AS TABELAS RECUSAM
# ###################################################################################
@pytest.mark.parametrize("values", [
    {"stock_quantity": -1},
    {"min_stock": -1},
    {"stock_quantity": 1, "is_active": False},
    {"name_key": ""},
    {"name_key": "arroz 1 kg"},
    {"number": 1},
    {"entity_id": OUTRA},  # a categoria e da Igreja
])
def test_produto_recusado(factory, values):
    with factory() as session:
        _product(session)
        _product(session, number=3, name_key="sal")
        with pytest.raises(IntegrityError):
            _product(session, **{"number": 2, "name_key": "massa", **values})


@pytest.mark.parametrize("kind,values", [
    ("entry", {}),  # sem origem
    ("entry", {"origin": "donation", "total": 5}),
    ("entry", {"origin": "purchase", "total": -1}),
    ("exit", {}),  # sem motivo nem departamento
    ("count", {}),  # sem motivo do acerto
    ("count", {"notes": "Contagem", "total": 5}),
    ("count", {"notes": "Contagem", "supplier_name": "Loja"}),
    ("count", {"notes": "Contagem", "voided_at": datetime(2027, 1, 1)}),  # anulado sem quem nem porque
])
def test_documento_recusado(factory, kind, values):
    with factory() as session, pytest.raises(IntegrityError):
        _document(session, kind, **values)


@pytest.mark.parametrize("missing", ["reason_id", "department_id"])
def test_saida_precisa_de_motivo_e_departamento(factory, missing):
    with factory() as session:
        values = {"reason_id": _list_id(session, "exit_reason"), "department_id": _department(session).id}
        _document(session, "exit", **values)
        with pytest.raises(IntegrityError):
            _document(session, "exit", number=2, **{**values, missing: None})


def test_saida_nao_aceita_departamento_de_outra_entidade(factory):
    with factory() as session:
        reason, department = _list_id(session, "exit_reason"), _department(session, OUTRA)
        with pytest.raises(IntegrityError):
            _document(session, "exit", reason_id=reason, department_id=department.id)


def test_o_mesmo_pedido_nao_grava_duas_vezes(factory):
    with factory() as session:
        _document(session, "entry", origin="donation")
        with pytest.raises(IntegrityError):
            _document(session, "entry", number=2, origin="donation", request_key="pedido-1")


def _line(session, document, product, kind, quantity, line_number=1, **values):
    session.add(SuppliesMovement(
        entity_id=IGREJA, document_id=document.id, product_id=product.id, kind=kind, quantity=quantity,
        line_number=line_number, **values))
    session.flush()


def test_o_mesmo_produto_entra_com_duas_validades_e_anula_se_uma_vez(factory):
    with factory() as session:
        product, document = _product(session), _document(session, "entry", origin="purchase", total=10)
        _line(session, document, product, "entry", 3, 1, expires_on=date(2027, 2, 1))
        _line(session, document, product, "entry", 2, 2, expires_on=date(2027, 6, 1))
        _line(session, document, product, "void", -3, 1)
        with pytest.raises(IntegrityError):
            _line(session, document, product, "void", -3, 1)


@pytest.mark.parametrize("kind,quantity,values", [
    ("entry", 0, {}), ("entry", -1, {}), ("exit", 1, {}), ("count", 0, {}), ("void", 1, {"expires_on": date(2027, 2, 1)}),
])
def test_movimento_recusado(factory, kind, quantity, values):
    with factory() as session:
        product, document = _product(session), _document(session, "entry", origin="donation")
        with pytest.raises(IntegrityError):
            _line(session, document, product, kind, quantity, **values)


# ###################################################################################
# (4) DEPARTAMENTO COM SAIDAS
# ###################################################################################
def test_departamento_com_saidas_nao_se_elimina(factory):
    repository = DepartmentsAdminRepository(get_admin_subprocess_config("departamentos"))
    with factory() as session:
        department = _department(session)
        _document(session, "exit", reason_id=_list_id(session, "exit_reason"), department_id=department.id)
        result = repository.delete_row(session, str(department.id), {"entity_id": IGREJA})
        assert result == (False, "in_supplies")
        assert "Mercadorias" in _departments_delete_message_v1(result[1])
        assert session.get(Department, department.id) is not None
