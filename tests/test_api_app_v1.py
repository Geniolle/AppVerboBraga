"""API do app: login por aparelho, menus e registos iguais aos do site para cada perfil. docs/specs/api-app-v1.md"""

from __future__ import annotations

import json
from urllib.parse import unquote_plus

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.app import create_app
from appgenesis.domains.auth.entity_login import set_entity_user_password
from appgenesis.models import (
    Base,
    Department,
    Entity,
    EntityMember,
    EntityUser,
    Member,
    MemberEntity,
    MobileSession,
    SidebarMenuSetting,
    User,
)
from appgenesis.routes import mobile_routes
from appgenesis.routes.profile.process_settings import subsequent_field_handlers as settings_routes
from appgenesis.services import access_filter, mobile_sessions, mobile_settings
from appgenesis.services.auth import hash_password
from appgenesis.services.page import get_page_data
from appgenesis.services.process_records_service import create_process_record, get_process_record

API = "/api/mobile/v1"
PASSWORD = "senha-forte-1"
PASSWORD_HASH = hash_password(PASSWORD)
COLABORADOR, LIDER, ADMIN, OUTRA = 1, 2, 3, 4
MENU, HIDDEN_MENU = "escala_x", "tesouraria_x"
TAB, DEPT, ROOM, NOTE, REASON, DAY = (
    "custom_registo", "custom_departamento", "custom_sala", "custom_nota", "custom_motivo", "custom_data",
)
FIELDS = [
    {"key": TAB, "label": "Registo", "field_type": "header"},
    {"key": DEPT, "label": "Departamento", "field_type": "list", "list_source_type": "automatic_sessions",
     "automatic_source_process_key": "departamentos", "automatic_source_field_key": "custom_departamentos"},
    {"key": ROOM, "label": "Sala", "field_type": "text"},
    {"key": NOTE, "label": "Nota do líder", "field_type": "text"},
    {"key": REASON, "label": "Motivo", "field_type": "text"},
    {"key": DAY, "label": "Data", "field_type": "date"},
]


def _config(**extra):
    keys = [field["key"] for field in FIELDS[1:]]
    return {
        "requires_admin": False, "shared_records": True, "process_list_config": {"layout": "list"}, "sidebar_section": "igreja",
        "additional_fields": FIELDS, "visible_fields": keys, "process_visible_fields": keys,
        "visible_field_headers": {key: TAB for key in keys},
        "process_visible_field_rows": [{"field_key": key, "header_key": TAB} for key in keys],
        # O motivo so aparece quando a sala e "Anulada".
        "subsequent_fields": [{"key": "r1", "trigger_field": ROOM, "field_key": REASON, "operator": "equals",
                               "trigger_value": "Anulada"}],
        **extra,
    }


ON = {"mobile_app": {"enabled": True, "shortcut": True, "order": 5, "view": "calendario"}}
FUNCTIONS = [
    {"key": "f_col", "status": "ativo", "system_profile": "default", "authorization_profiles": ["p_col"],
     "user_ids": [COLABORADOR, OUTRA]},
    {"key": "f_lid", "status": "ativo", "system_profile": "default", "authorization_profiles": ["p_lid"],
     "user_ids": [LIDER], "department_id": "1", "role_id": "9"},
    {"key": "f_adm", "status": "ativo", "system_profile": "owner", "authorization_profiles": [], "all_menus": True,
     "user_ids": [ADMIN]},
]
PROFILES = [
    {"key": "p_col", "status": "ativo", "menu_origin": MENU, "authorization_level": "v2:exibir",
     "condicao": "registo_utilizador", "objeto": ",".join(f"{MENU}.{key}:v" for key in (DEPT, ROOM, REASON, DAY))},
    {"key": "p_lid", "status": "ativo", "menu_origin": MENU, "authorization_level": "v2:exibir,criar,editar",
     "condicao": "departamento_funcao"},
]


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _person(session, key, name, entity_id=1):
    email = f"u{key}@x.pt"
    session.add(Member(id=key, full_name=name, primary_phone=f"91{key}", email=email))
    session.flush()
    session.add_all([
        MemberEntity(member_id=key, entity_id=entity_id, status="active"),
        User(id=key, member_id=key, login_email=email, password_hash="x", account_status="active"),
        EntityMember(entity_id=entity_id, id=key, legacy_member_id=key, full_name=name, primary_phone=f"91{key}"),
    ])
    session.flush()
    session.add(EntityUser(
        entity_id=entity_id, id=key, member_id=key, login_email=email, account_status="active", password_hash=PASSWORD_HASH))
    session.flush()


@pytest.fixture()
def factory(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
    with make() as session:
        session.add_all([
            Entity(id=1, name="Entidade Um", entity_number=1001, profile_scope="legado", is_active=True),
            Entity(id=2, name="Entidade Dois", entity_number=1002, profile_scope="legado", is_active=True),
        ])
        session.flush()
        session.add_all([Department(id=1, entity_id=1, name="Crianças", is_active=True),
                         Department(id=2, entity_id=1, name="Louvor", is_active=True)])
        _person(session, COLABORADOR, "Colaborador Teste")
        _person(session, LIDER, "Líder Teste")
        _person(session, ADMIN, "Administrador Teste")
        _person(session, OUTRA, "Pessoa Dois", entity_id=2)
        for entity_id in (1, 2):
            session.add(SidebarMenuSetting(
                entity_id=entity_id, menu_key=MENU, menu_label="Escala", menu_config=json.dumps(_config(**ON))))
        session.add(SidebarMenuSetting(
            entity_id=1, menu_key=HIDDEN_MENU, menu_label="Tesouraria", menu_config=json.dumps(_config())))
        for name, entity_id, author, values in (
            ("meu", 1, COLABORADOR, {DEPT: "Louvor", ROOM: "Sala A", NOTE: "segredo", REASON: "escondido"}),
            ("criancas", 1, ADMIN, {DEPT: "Crianças", ROOM: "Anulada", NOTE: "nota", REASON: "chuva"}),
            ("louvor", 1, ADMIN, {DEPT: "Louvor", ROOM: "Sala B"}),
            ("outra", 2, OUTRA, {DEPT: "Crianças", ROOM: "Sala Z"}),
        ):
            session.info[name] = create_process_record(
                session, entity_id=entity_id, menu_key=MENU, section_key=TAB, created_by_user_id=author,
                values={DAY: "2027-01-10", **values})
        make.ids = dict(session.info)
        session.commit()
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: FUNCTIONS)
    monkeypatch.setattr(
        access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: PROFILES)
    monkeypatch.setattr(
        access_filter, "_membership_pairs",
        lambda s, entity_id, user_id: frozenset({("1", "9")} if user_id == LIDER else ()))
    monkeypatch.setattr(mobile_routes, "SessionLocal", make)
    monkeypatch.setattr(settings_routes, "SessionLocal", make)
    yield make
    engine.dispose()


@pytest.fixture()
def client(factory):
    return TestClient(create_app())


def _login(client, user, password=PASSWORD, **extra):
    return client.post(f"{API}/auth/login", json={
        "email": f"u{user}@x.pt", "password": password,
        "device": {"name": "Telemóvel", "platform": "android", "app_version": "1.0"}, **extra})


def _auth(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _records(client, user, menu=MENU, **params):
    return client.get(f"{API}/menus/{menu}/records", headers=_auth(_login(client, user).json()), params=params)


# ###################################################################################
# (1) LOGIN E SESSAO
# ###################################################################################
def test_login_devolve_tokens_perfil_e_nenhum_cookie(client, factory):
    response = _login(client, COLABORADOR)
    data = response.json()
    assert response.status_code == 200 and data["status"] == "ok"
    # photo_url: foto de perfil do site ("" quando a pessoa não tem foto). Ver tests/test_mobile_photo_v1.py.
    assert data["user"] == {"id": 1, "name": "Colaborador Teste", "email": "u1@x.pt", "photo_url": ""}
    assert data["entity"]["id"] == 1
    assert "set-cookie" not in response.headers and response.headers["cache-control"] == "no-store"
    with factory() as session:
        row = session.scalars(select(MobileSession)).one()
        stored = " ".join(str(value) for value in vars(row).values())
    assert data["refresh_token"].partition(".")[2] not in stored and data["access_token"] not in stored


def test_login_errado_e_limite_de_tentativas_do_site(client):
    for _ in range(10):
        response = _login(client, COLABORADOR, "errada-123")
        assert response.status_code == 401 and response.json()["detail"]["code"] == "LOGIN_RECUSADO"
    blocked = _login(client, COLABORADOR)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0


def test_pedido_invalido_nao_repete_a_palavra_passe(client):
    response = client.post(f"{API}/auth/login", json={"password": "segredo-123"})
    assert response.status_code == 422 and "segredo-123" not in response.text


def test_duas_entidades_com_a_mesma_palavra_passe_escolhe_a_entidade(client, factory):
    with factory() as session:
        session.add(MemberEntity(member_id=COLABORADOR, entity_id=2, status="active"))
        session.add(EntityMember(entity_id=2, id=50, legacy_member_id=COLABORADOR, full_name="Colaborador Teste"))
        session.flush()
        session.add(EntityUser(entity_id=2, id=50, member_id=50, login_email="u1@x.pt", account_status="active"))
        session.flush()
        set_entity_user_password(session, 2, 50, PASSWORD)
        session.commit()
    choice = _login(client, COLABORADOR).json()
    assert choice["status"] == "escolher_entidade" and "access_token" not in choice
    assert {item["entity_id"] for item in choice["entities"]} == {1, 2}
    with factory() as session:
        session.get(Entity, 2).login_directory = "entidade-dois"
        session.commit()
    assert _login(client, COLABORADOR, login_directory="@Entidade-Dois").json()["entity"]["id"] == 2
    assert _login(client, COLABORADOR, login_directory="nao-existe").status_code == 401
    body = {"token": choice["token"], "entity_id": 2, "entity_user_id": 50}
    assert client.post(f"{API}/auth/choose-entity", json=body).json()["entity"]["id"] == 2
    assert client.post(f"{API}/auth/choose-entity", json={**body, "entity_id": 7}).status_code == 400


@pytest.mark.parametrize("path", ["/me", "/devices", "/menus", f"/menus/{MENU}/records", f"/menus/{MENU}/records/x"])
@pytest.mark.parametrize("header", [None, "Bearer ", "Bearer abc", "Bearer a.1.b", "Basic abc", "Bearer é.9.é"])
def test_sem_token_valido_nada_responde(client, path, header):
    headers = {"Authorization": header.encode("latin-1")} if header else {}
    assert client.get(API + path, headers=headers).status_code == 401


def test_cookie_do_site_nao_abre_a_api(client, monkeypatch):
    # Mesmo com sessao do site no browser, a API so aceita o token.
    monkeypatch.setattr(mobile_sessions, "get_current_user", lambda *a, **k: pytest.fail("nao devia ler a sessao"))
    client.cookies.set("session", "qualquer")
    assert client.get(f"{API}/me").status_code == 401


def test_token_de_acesso_expira_e_nao_se_altera(client, monkeypatch):
    tokens = _login(client, COLABORADOR).json()
    session_id, expiry, signature = tokens["access_token"].split(".")
    forged = {"Authorization": f"Bearer {session_id}.{int(expiry) + 9999}.{signature}"}
    assert client.get(f"{API}/me", headers=forged).status_code == 401
    assert client.get(f"{API}/me", headers=_auth(tokens)).status_code == 200
    now = mobile_sessions.time()
    monkeypatch.setattr(mobile_sessions, "time", lambda: now + mobile_sessions.ACCESS_SECONDS + 1)
    assert client.get(f"{API}/me", headers=_auth(tokens)).status_code == 401


def _refresh(client, token):
    return client.post(f"{API}/auth/refresh", json={"refresh_token": token})


def test_renovar_troca_o_token_e_aceita_uma_repeticao_imediata(client):
    first = _login(client, COLABORADOR).json()["refresh_token"]
    second = _refresh(client, first).json()["refresh_token"]
    assert second != first
    retry = _refresh(client, first)
    assert retry.status_code == 200
    assert client.get(f"{API}/me", headers=_auth(retry.json())).status_code == 200


def test_token_de_renovacao_antigo_fecha_o_aparelho(client, monkeypatch):
    first = _login(client, COLABORADOR).json()["refresh_token"]
    current = _refresh(client, first).json()
    now = mobile_sessions.time()
    monkeypatch.setattr(mobile_sessions, "time", lambda: now + mobile_sessions.ROTATION_GRACE_SECONDS + 2)
    assert _refresh(client, first).status_code == 401
    assert _refresh(client, current["refresh_token"]).status_code == 401
    assert client.get(f"{API}/me", headers=_auth(current)).status_code == 401


@pytest.mark.parametrize("days, open_", [(29, True), (31, False)])
def test_sem_uso_a_sessao_expira(client, monkeypatch, days, open_):
    token = _login(client, COLABORADOR).json()["refresh_token"]
    now = mobile_sessions.time()
    monkeypatch.setattr(mobile_sessions, "time", lambda: now + days * 86400)
    assert (_refresh(client, token).status_code == 200) is open_


def test_mesmo_em_uso_a_sessao_acaba_aos_180_dias(client, monkeypatch):
    token, now = _login(client, COLABORADOR).json()["refresh_token"], mobile_sessions.time()
    statuses = []
    for days in range(20, 200, 20):
        monkeypatch.setattr(mobile_sessions, "time", lambda days=days: now + days * 86400)
        response = _refresh(client, token)
        statuses.append(response.status_code)
        token = response.json().get("refresh_token", token)
    assert statuses == [200] * 8 + [401]


def _block_account(session):
    session.get(User, COLABORADOR).account_status = "blocked"


def _change_password(session):
    set_entity_user_password(session, 1, COLABORADOR, "outra-senha-2")


def _unlink(session):
    session.scalars(select(MemberEntity).where(MemberEntity.member_id == COLABORADOR)).one().status = "inactive"


def _close_entity(session):
    session.get(Entity, 1).is_active = False


@pytest.mark.parametrize("change", [_block_account, _change_password, _unlink, _close_entity])
def test_o_que_fecha_o_site_fecha_o_app_no_pedido_seguinte(client, factory, change):
    tokens = _login(client, COLABORADOR).json()
    with factory() as session:
        change(session)
        session.commit()
    assert client.get(f"{API}/me", headers=_auth(tokens)).status_code == 401
    assert _refresh(client, tokens["refresh_token"]).status_code == 401


def test_aparelhos_so_se_veem_e_fecham_os_da_propria_conta(client):
    phone, tablet = _login(client, COLABORADOR).json(), _login(client, COLABORADOR).json()
    other = _login(client, LIDER).json()
    devices = client.get(f"{API}/devices", headers=_auth(phone)).json()["devices"]
    assert len(devices) == 2 and sum(device["current"] for device in devices) == 1
    tablet_id = next(device["id"] for device in devices if not device["current"])
    assert client.post(f"{API}/devices/{tablet_id}/revoke", headers=_auth(other)).status_code == 404
    assert client.get(f"{API}/me", headers=_auth(tablet)).status_code == 200
    assert client.post(f"{API}/devices/{tablet_id}/revoke", headers=_auth(phone)).status_code == 200
    assert client.get(f"{API}/me", headers=_auth(tablet)).status_code == 401
    assert _logout(client, phone["refresh_token"]).status_code == 200
    assert client.get(f"{API}/me", headers=_auth(phone)).status_code == 401


def _logout(client, token):
    return client.post(f"{API}/auth/logout", json={"refresh_token": token})


def test_sair_funciona_com_o_token_de_acesso_expirado(client, monkeypatch):
    first = _login(client, COLABORADOR).json()["refresh_token"]
    # A resposta desta renovacao "perdeu-se": o app so tem o token anterior.
    current = _refresh(client, first).json()["refresh_token"]
    now = mobile_sessions.time()
    monkeypatch.setattr(mobile_sessions, "time", lambda: now + 3600)
    assert _logout(client, first).status_code == 200
    assert _refresh(client, current).status_code == 401


def test_sair_exige_o_token_do_proprio_aparelho(client):
    tokens = _login(client, COLABORADOR).json()
    session_id = tokens["refresh_token"].partition(".")[0]
    for token in ("", "abc", f"{session_id}.inventado", session_id, tokens["access_token"]):
        assert _logout(client, token).status_code == 401
    assert client.get(f"{API}/me", headers=_auth(tokens)).status_code == 200


def test_limite_de_aparelhos_fecha_o_mais_antigo(client, monkeypatch):
    now = mobile_sessions.time()
    other = _login(client, LIDER).json()
    opened = []
    for index in range(mobile_sessions.MAX_DEVICES + 1):
        monkeypatch.setattr(mobile_sessions, "time", lambda index=index: now + index)
        opened.append(_login(client, COLABORADOR).json())
    statuses = [client.get(f"{API}/me", headers=_auth(tokens)).status_code for tokens in opened]
    assert statuses == [401] + [200] * mobile_sessions.MAX_DEVICES
    assert client.get(f"{API}/me", headers=_auth(other)).status_code == 200


def test_aparelhos_de_outra_entidade_da_mesma_conta_tambem_se_veem_e_fecham(client, factory):
    with factory() as session:
        session.add(MemberEntity(member_id=COLABORADOR, entity_id=2, status="active"))
        session.add(EntityMember(entity_id=2, id=50, legacy_member_id=COLABORADOR, full_name="Colaborador Teste"))
        session.flush()
        session.add(EntityUser(
            entity_id=2, id=50, member_id=50, login_email="u1@x.pt", account_status="active", password_hash=PASSWORD_HASH))
        session.get(Entity, 1).login_directory, session.get(Entity, 2).login_directory = "entidade-um", "entidade-dois"
        session.commit()
    one = _login(client, COLABORADOR, login_directory="entidade-um").json()
    two = _login(client, COLABORADOR, login_directory="entidade-dois").json()
    devices = client.get(f"{API}/devices", headers=_auth(one)).json()["devices"]
    assert {device["entity_name"] for device in devices} == {"Entidade Um", "Entidade Dois"}
    other_id = next(device["id"] for device in devices if not device["current"])
    assert client.post(f"{API}/devices/{other_id}/revoke", headers=_auth(one)).status_code == 200
    assert client.get(f"{API}/me", headers=_auth(two)).status_code == 401


# ###################################################################################
# (2) MENUS E REGISTOS POR PERFIL
# ###################################################################################
@pytest.mark.parametrize("user, actions", [
    (COLABORADOR, ["exibir"]), (LIDER, ["criar", "editar", "exibir"]),
    (ADMIN, ["criar", "editar", "eliminar", "exibir"]),
])
def test_menus_so_os_ligados_ao_app_e_nunca_configuracao(client, factory, user, actions):
    with factory() as session:
        # Mesmo que alguem ligue um menu de sistema diretamente na BD, o app nao o mostra.
        for key in ("administrativo", "sessoes", "empresa"):
            session.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=key, menu_config=json.dumps(ON)))
        session.commit()
    headers = _auth(_login(client, user).json())
    menus = client.get(f"{API}/menus", headers=headers).json()["menus"]
    assert [menu["key"] for menu in menus] == [MENU]
    assert (menus[0]["kind"], menus[0]["view"], menus[0]["shortcut"]) == ("registos", "calendario", True)
    assert menus[0]["actions"] == actions
    for key in ("administrativo", "sessoes", "empresa", HIDDEN_MENU, "nao_existe"):
        assert client.get(f"{API}/menus/{key}/records", headers=headers).status_code == 404


@pytest.mark.parametrize("user, expected", [
    (COLABORADOR, {"meu"}), (LIDER, {"criancas"}), (ADMIN, {"meu", "criancas", "louvor"}),
])
def test_registos_sao_os_mesmos_do_site(client, factory, user, expected):
    ids = {factory.ids[name] for name in expected}
    assert {row["id"] for row in _records(client, user).json()["records"]} == ids
    with factory() as session:
        page = get_page_data(session, user, f"u{user}@x.pt", 1)
    assert {row["record_id"] for row in page["menu_process_history_map"][MENU]} == ids
    headers = _auth(_login(client, user).json())
    for name, record_id in factory.ids.items():
        status = client.get(f"{API}/menus/{MENU}/records/{record_id}", headers=headers).status_code
        assert status == (200 if name in expected else 404), name


def test_entidades_nao_se_misturam(client, factory):
    rows = _records(client, OUTRA).json()["records"]
    assert [row["id"] for row in rows] == [factory.ids["outra"]]


def test_so_saem_campos_visiveis_neste_registo(client, factory):
    data = _records(client, COLABORADOR).json()
    # Nota: fora do Objeto do perfil. Motivo: campo subsequente cuja condicao nao se cumpre.
    assert {field["key"] for field in data["fields"]} == {DEPT, ROOM, REASON, DAY}
    assert set(data["records"][0]["values"]) == {DEPT, ROOM, DAY}
    assert "segredo" not in json.dumps(data) and "escondido" not in json.dumps(data)
    by_id = {row["id"]: row["values"] for row in _records(client, ADMIN).json()["records"]}
    assert by_id[factory.ids["criancas"]][REASON] == "chuva" and by_id[factory.ids["meu"]][NOTE] == "segredo"


def test_pesquisa_nao_revela_campos_ocultos(client):
    assert _records(client, COLABORADOR, q="segredo").json()["total"] == 0
    assert _records(client, COLABORADOR, q="escondido").json()["total"] == 0
    assert _records(client, COLABORADOR, q="sala a").json()["total"] == 1


@pytest.mark.parametrize("field_key, value, colaborador, admin", [
    (NOTE, "segredo", None, 1),        # fora do Objeto do colaborador: nem a aba aparece
    (REASON, "escondido", 0, 0),       # campo subsequente que nao se mostra neste registo
    (ROOM, "sala a", 1, 1),
])
def test_aba_de_consulta_nao_revela_campos_ocultos(client, factory, field_key, value, colaborador, admin):
    tab = {"key": "consulta_1", "label": "Consulta", "source_section": TAB, "field_key": field_key, "value": value}
    with factory() as session:
        row = session.scalars(select(SidebarMenuSetting).where(
            SidebarMenuSetting.menu_key == MENU, SidebarMenuSetting.entity_id == 1)).one()
        row.menu_config = json.dumps(_config(**ON, query_tabs=[tab]))
        session.commit()
    for user, expected in ((COLABORADOR, colaborador), (ADMIN, admin)):
        data = _records(client, user, tab="consulta_1").json()
        assert ("consulta_1" in {item["key"] for item in data["tabs"]}) is (expected is not None)
        assert data["total"] == (expected or 0)


def test_abas_estado_e_paginas(client):
    data = _records(client, ADMIN, limit=2).json()
    assert data["tabs"] == [{"key": TAB, "label": "Registo"}]
    assert (len(data["records"]), data["total"]) == (2, 3)
    assert len(_records(client, ADMIN, limit=2, offset=2).json()["records"]) == 1
    assert _records(client, ADMIN, tab=TAB).json()["total"] == 3
    assert _records(client, ADMIN, tab="outra").json()["total"] == 0
    assert _records(client, ADMIN, state="inativo").json()["total"] == 0
    assert _records(client, ADMIN, limit=5000).status_code == 422


def test_menu_com_registos_sem_formato_de_lista(client, factory):
    with factory() as session:
        row = session.scalars(select(SidebarMenuSetting).where(
            SidebarMenuSetting.menu_key == MENU, SidebarMenuSetting.entity_id == 1)).one()
        row.menu_config = json.dumps(_config(**ON, process_list_config={"uses_record_history": True}))
        session.commit()
    headers = _auth(_login(client, ADMIN).json())
    assert client.get(f"{API}/menus", headers=headers).json()["menus"][0]["kind"] == "registos"
    data = client.get(f"{API}/menus/{MENU}/records", headers=headers).json()
    assert data["total"] == 3 and all(field["in_list"] for field in data["fields"])


def test_tipo_que_o_app_nao_conhece_aponta_para_o_site(client, factory):
    with factory() as session:
        row = session.scalars(select(SidebarMenuSetting).where(
            SidebarMenuSetting.menu_key == MENU, SidebarMenuSetting.entity_id == 1)).one()
        config = json.loads(row.menu_config)
        config["additional_fields"][2]["field_type"] = "rows"
        row.menu_config = json.dumps(config)
        session.commit()
    data = _records(client, ADMIN).json()
    assert {field["key"]: field["supported"] for field in data["fields"]}[ROOM] is False
    assert all(ROOM not in row["values"] for row in data["records"])


# ###################################################################################
# (3) OPCAO APLICATIVO EM DEFINICOES
# ###################################################################################
def _save(factory, menu=HIDDEN_MENU, entity_id=1, **changes):
    values = {"enabled": True, "shortcut": False, "order": "2", "view": "lista", **changes}
    with factory() as session:
        return mobile_settings.update_mobile_app_settings_v1(session, menu, entity_id=entity_id, **values)


def _stored(factory, menu=HIDDEN_MENU, entity_id=1):
    with factory() as session:
        return json.loads(session.scalars(select(SidebarMenuSetting.menu_config).where(
            SidebarMenuSetting.menu_key == menu, SidebarMenuSetting.entity_id == entity_id)).one())


def test_ligar_ordenar_e_desligar_sem_tocar_no_resto(client, factory):
    before = _stored(factory)
    assert _save(factory) == (True, "")
    headers = _auth(_login(client, ADMIN).json())
    menus = client.get(f"{API}/menus", headers=headers).json()["menus"]
    # A-Z pelo nome, como no site: a ordem manual do app (order 2) já não decide.
    assert [menu["key"] for menu in menus] == [MENU, HIDDEN_MENU]
    # Ligar no app nao da acesso: o colaborador nao ve este menu no site, logo tambem nao no app.
    assert [m["key"] for m in client.get(
        f"{API}/menus", headers=_auth(_login(client, COLABORADOR).json())).json()["menus"]] == [MENU]
    assert _save(factory, enabled=False) == (True, "")
    assert _stored(factory) == before


@pytest.mark.parametrize("changes, message", [
    ({"menu": "administrativo"}, "só do site"), ({"menu": "sessoes"}, "só do site"),
    ({"menu": "nao_existe"}, "não encontrado"), ({"entity_id": 2}, "partilhado"), ({"entity_id": None}, "partilhado"),
    ({"order": "0"}, "ordem"), ({"order": "abc"}, "ordem"), ({"order": "²"}, "ordem"), ({"view": "mapa"}, "mostrar"),
])
def test_valores_recusados(factory, changes, message):
    before = _stored(factory)
    ok, error = _save(factory, **changes)
    assert not ok and message in error
    assert _stored(factory) == before


def test_maximo_de_dois_atalhos(factory):
    assert _save(factory, shortcut=True)[0]
    with factory() as session:
        session.add(SidebarMenuSetting(
            entity_id=1, menu_key="terceiro_x", menu_label="Terceiro", menu_config=json.dumps(_config())))
        session.commit()
    ok, error = _save(factory, menu="terceiro_x", shortcut=True)
    assert not ok and "atalhos" in error
    assert _save(factory, menu="terceiro_x")[0]
    # Voltar a gravar um atalho que ja existe nao conta duas vezes.
    assert _save(factory, shortcut=True)[0]


@pytest.mark.parametrize("allowed", [True, False])
def test_rota_de_definicoes_exige_permissao(factory, monkeypatch, allowed):
    monkeypatch.setattr(settings_routes, "get_current_user", lambda *a: {"id": ADMIN})
    monkeypatch.setattr(settings_routes, "get_session_entity_id", lambda *a: 1)
    monkeypatch.setattr(settings_routes, "can_act_on_menu_v1", lambda *a, **k: allowed)
    monkeypatch.setattr("appgenesis.services.transport_requests.transport_enabled", lambda: False)
    response = TestClient(create_app()).post(
        "/settings/menu/mobile-app", headers={"Origin": "http://testserver"}, follow_redirects=False,
        data={"menu_key": HIDDEN_MENU, "mobile_enabled": "1", "mobile_view": "lista"})
    location = unquote_plus(response.headers["location"])
    assert ("Aplicativo atualizado" in location) is allowed
    assert ("mobile_app" in _stored(factory)) is allowed


def test_atalho_do_aplicativo_grava_sem_request_de_transporte(factory, monkeypatch):
    # Com transportes ativos e sem request atual, o site recusa; o aplicativo não é configuração do site.
    monkeypatch.setattr(settings_routes, "get_current_user", lambda *a: {"id": ADMIN})
    monkeypatch.setattr(settings_routes, "get_session_entity_id", lambda *a: 1)
    monkeypatch.setattr(settings_routes, "can_act_on_menu_v1", lambda *a, **k: True)
    monkeypatch.setattr("appgenesis.services.transport_requests.transport_enabled", lambda: True)
    monkeypatch.setattr("appgenesis.services.transport_requests.get_current_request", lambda *a, **k: None)
    response = TestClient(create_app()).post(
        "/settings/menu/mobile-app", headers={"Origin": "http://testserver"}, follow_redirects=False,
        data={"menu_key": HIDDEN_MENU, "mobile_enabled": "1", "mobile_shortcut": "1", "mobile_view": "lista"})
    location = unquote_plus(response.headers["location"])
    assert "Aplicativo atualizado" in location
    assert "request" not in location.lower()
    assert "mobile_app" in _stored(factory)


def _list_menu(factory):
    """O menu com Departamento, Sala e Nota como colunas da lista."""
    columns = [{"key": key, "label": key, "source_kind": "field", "field_key": key} for key in (DEPT, ROOM, NOTE)]

    def change(config):
        config["process_list_columns"] = columns
        config["process_list_config"] = {"layout": "list", "columns": columns}
    _change_config(factory, change)


def test_campo_desmarcado_sai_da_lista_do_app_e_fica_no_detalhe(client, factory):
    _list_menu(factory)

    def in_list():
        return {field["key"] for field in _records(client, ADMIN).json()["fields"] if field["in_list"]}
    values = [row["values"] for row in _records(client, ADMIN).json()["records"]]
    assert in_list() == {DEPT, ROOM, NOTE}
    assert _save(factory, menu=MENU, list_fields=[DEPT, NOTE]) == (True, "")
    assert in_list() == {DEPT, NOTE}
    # O valor continua a sair: o detalhe mostra-o.
    assert [row["values"] for row in _records(client, ADMIN).json()["records"]] == values
    # Um pedido sem a escolha dos campos nao a apaga; marcar tudo limpa-a.
    assert _save(factory, menu=MENU)[0] and in_list() == {DEPT, NOTE}
    assert _save(factory, menu=MENU, list_fields=[DEPT, ROOM, NOTE])[0]
    assert "list_hidden" not in _stored(factory, menu=MENU)["mobile_app"]


def test_lista_do_app_fica_sempre_com_um_campo(factory):
    _list_menu(factory)
    before = _stored(factory, menu=MENU)
    ok, error = _save(factory, menu=MENU, list_fields=[])
    assert not ok and "pelo menos um campo" in error
    assert _stored(factory, menu=MENU) == before


def test_formulario_so_para_quem_criou_o_menu_e_nunca_nos_de_sistema():
    setting = {"key": MENU, "owner_entity_id": 1, "menu_config": _config(**ON)}
    editor = mobile_settings.mobile_settings_editor_v1(setting, 1)
    assert (editor["enabled"], editor["order"], editor["has_date"]) == (True, 5, True)
    assert mobile_settings.mobile_settings_editor_v1(setting, 2) is None
    assert mobile_settings.mobile_settings_editor_v1({**setting, "key": "sessoes"}, 1) is None
    assert mobile_settings.mobile_settings_editor_v1(None, 1) is None


# ###################################################################################
# (4) CRIAR, EDITAR, ESTADO E ELIMINAR
# ###################################################################################
def _post(client, user, path, **body):
    return client.post(f"{API}/menus/{MENU}{path}", headers=_auth(_login(client, user).json()), json=body)


def _values(factory, record_id):
    with factory() as session:
        row = get_process_record(session, entity_id=1, menu_key=MENU, record_id=record_id)
        return row and row["values"]


def _change_config(factory, change):
    with factory() as session:
        row = session.scalars(select(SidebarMenuSetting).where(
            SidebarMenuSetting.menu_key == MENU, SidebarMenuSetting.entity_id == 1)).one()
        config = json.loads(row.menu_config)
        change(config)
        row.menu_config = json.dumps(config)
        session.commit()


def _by_key(response):
    return {field["key"]: field for field in response.json()["fields"]}


NEW = {DEPT: "Crianças", ROOM: "Sala C", DAY: "2027-02-01"}


@pytest.mark.parametrize("path, body", [
    ("/form", {}), ("/records", {"tab": TAB, "values": NEW}), ("/records/x", {"values": NEW}),
    ("/records/x/state", {"state": "inativo"}), ("/records/x/delete", {}),
])
def test_gravar_sem_token_nao_responde(client, path, body):
    assert client.post(f"{API}/menus/{MENU}{path}", json=body).status_code == 401


def test_criar_editar_inativar_e_eliminar(client, factory):
    created = _post(client, ADMIN, "/records", tab=TAB, values=NEW)
    assert created.status_code == 200, created.text
    record_id = created.json()["record_id"]
    assert _values(factory, record_id) == NEW
    # So vai o que mudou: o resto fica como estava.
    assert _post(client, ADMIN, f"/records/{record_id}", values={ROOM: "Sala D"}).status_code == 200
    assert _values(factory, record_id) == {**NEW, ROOM: "Sala D"}
    # Ativo nao se elimina, como no site.
    assert _post(client, ADMIN, f"/records/{record_id}/delete").status_code == 403
    assert _post(client, ADMIN, f"/records/{record_id}/state", state="inativo").status_code == 200
    assert _records(client, ADMIN, state="inativo").json()["total"] == 1
    assert _post(client, ADMIN, f"/records/{record_id}/delete").status_code == 200
    assert _values(factory, record_id) is None


def test_colaborador_so_de_leitura_nao_grava_nada(client, factory):
    mine = factory.ids["meu"]
    before = _values(factory, mine)
    assert _records(client, COLABORADOR).json()["create_tabs"] == []
    headers = _auth(_login(client, COLABORADOR).json())
    assert client.get(f"{API}/menus/{MENU}/records/{mine}", headers=headers).json()["actions"] == []
    for path, body in (
        ("/form", {}), ("/form", {"record_id": mine}), ("/records", {"tab": TAB, "values": NEW}),
        (f"/records/{mine}", {"values": {ROOM: "X"}}), (f"/records/{mine}/state", {"state": "inativo"}),
        (f"/records/{mine}/delete", {}),
    ):
        response = _post(client, COLABORADOR, path, **body)
        assert response.status_code == 403 and response.json()["detail"]["code"] == "SEM_PERMISSAO", path
    assert _values(factory, mine) == before and _records(client, ADMIN).json()["total"] == 3


def test_lider_so_mexe_no_seu_departamento_e_nao_elimina(client, factory):
    headers = _auth(_login(client, LIDER).json())
    detail = client.get(f"{API}/menus/{MENU}/records/{factory.ids['criancas']}", headers=headers).json()
    assert detail["actions"] == ["editar", "estado"]
    for name in ("meu", "louvor", "outra"):
        for path, body in (("", {"values": {ROOM: "X"}}), ("/state", {"state": "inativo"}), ("/delete", {})):
            assert _post(client, LIDER, f"/records/{factory.ids[name]}{path}", **body).status_code == 404, (name, path)
        assert _post(client, LIDER, "/form", record_id=factory.ids[name]).status_code == 404
    assert _post(client, LIDER, f"/records/{factory.ids['criancas']}", values={ROOM: "Sala N"}).status_code == 200
    # Criar ou passar para outro departamento e recusado.
    for response in (
        _post(client, LIDER, "/records", tab=TAB, values={**NEW, DEPT: "Louvor"}),
        _post(client, LIDER, f"/records/{factory.ids['criancas']}", values={DEPT: "Louvor"}),
    ):
        assert response.status_code == 422 and response.json()["detail"]["code"] == "RECUSADO"
    assert _values(factory, factory.ids["criancas"])[DEPT] == "Crianças"


def test_menus_fora_do_app_nao_gravam(client):
    headers = _auth(_login(client, ADMIN).json())
    for menu in ("administrativo", "sessoes", "empresa", HIDDEN_MENU, "nao_existe"):
        for path, body in (("form", {}), ("records", {"tab": TAB, "values": NEW}), ("records/x/delete", {})):
            assert client.post(f"{API}/menus/{menu}/{path}", headers=headers, json=body).status_code == 404


def _edit_profile(monkeypatch):
    # O colaborador passa a editar os seus, sem ver a Nota e com a Data so de leitura.
    profile = {**PROFILES[0], "authorization_level": "v2:exibir,criar,editar", "objeto": ",".join(
        [f"{MENU}.{key}" for key in (DEPT, ROOM, REASON)] + [f"{MENU}.{DAY}:v"])}
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows",
                        lambda self, s, context=None: [profile, PROFILES[1]])


def test_campos_que_a_pessoa_nao_ve_ficam_como_estavam(client, factory, monkeypatch):
    _edit_profile(monkeypatch)
    mine = factory.ids["meu"]
    form = _post(client, COLABORADOR, "/form", record_id=mine)
    fields = _by_key(form)
    assert NOTE not in fields and "segredo" not in form.text
    assert (fields[DAY]["editable"], fields[ROOM]["editable"]) == (False, True)
    assert _post(client, COLABORADOR, f"/records/{mine}", values={ROOM: "Sala Z"}).status_code == 200
    after = _values(factory, mine)
    assert (after[ROOM], after[NOTE], after[DAY]) == ("Sala Z", "segredo", "2027-01-10")
    for values in ({NOTE: "mudei"}, {DAY: "2028-01-01"}, {"custom_inventado": "x"}):
        refused = _post(client, COLABORADOR, f"/records/{mine}", values=values)
        assert refused.status_code == 422 and "segredo" not in refused.text
    assert _values(factory, mine) == after
    # Registos de outras pessoas continuam a nao existir.
    assert _post(client, COLABORADOR, f"/records/{factory.ids['louvor']}", values={ROOM: "X"}).status_code == 404


def test_so_com_campos_de_leitura_nao_ha_formulario_vazio(client, factory, monkeypatch):
    # O perfil da criar e editar, mas todos os campos sao so de leitura.
    profile = {**PROFILES[0], "authorization_level": "v2:exibir,criar,editar"}
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows",
                        lambda self, s, context=None: [profile, PROFILES[1]])
    mine = factory.ids["meu"]
    assert _records(client, COLABORADOR).json()["create_tabs"] == []
    headers = _auth(_login(client, COLABORADOR).json())
    assert "editar" not in client.get(f"{API}/menus/{MENU}/records/{mine}", headers=headers).json()["actions"]
    for body in ({"tab": TAB}, {"record_id": mine}):
        assert _post(client, COLABORADOR, "/form", **body).status_code == 403


def test_formulario_segue_as_regras_e_o_que_se_esconde_nao_se_grava(client, factory):
    fields = _by_key(_post(client, ADMIN, "/form", tab=TAB))
    assert REASON not in fields and fields[ROOM]["refresh"] is True and fields[DAY]["refresh"] is False
    assert REASON in _by_key(_post(client, ADMIN, "/form", tab=TAB, values={ROOM: "Anulada"}))
    children = factory.ids["criancas"]
    assert _by_key(_post(client, ADMIN, "/form", record_id=children))[REASON]["value"] == "chuva"
    assert _post(client, ADMIN, f"/records/{children}", values={ROOM: "Sala A"}).status_code == 200
    assert REASON not in _values(factory, children)


def test_campo_fora_do_formulario_nao_conta_nem_abre_outros(client, factory):
    # O motivo so existe com "Anulada"; a nota so existe com motivo. Mandar os dois a mao nao grava nenhum.
    def change(config):
        config["subsequent_fields"].append({
            "key": "r2", "trigger_field": REASON, "operator": "is_not_empty", "trigger_value": "", "field_key": NOTE})

    _change_config(factory, change)
    created = _post(client, ADMIN, "/records", tab=TAB, values={**NEW, REASON: "chuva", NOTE: "x"})
    assert created.status_code == 200, created.text
    assert _values(factory, created.json()["record_id"]) == NEW


def test_valores_que_o_formulario_do_site_nao_deixa_escolher(client, factory):
    _change_config(factory, lambda config: config["additional_fields"].__setitem__(1, {
        "key": DEPT, "label": "Departamento", "field_type": "list", "list_source_type": "manual",
        "manual_list_items": ["Crianças", "Louvor"], "is_required": True}))
    form = _by_key(_post(client, ADMIN, "/form", tab=TAB))
    assert form[DEPT]["options"] == ["Crianças", "Louvor"] and form[DEPT]["required"] is True
    for values, label in (
        ({DEPT: "Inventado"}, "Departamento"), ({DEPT: ""}, "Departamento"), ({DAY: "31/02/2027"}, "Data"),
        ({DAY: "2027-02-31"}, "Data"), ({ROOM: "x" * 300}, "Sala"),
    ):
        response = _post(client, ADMIN, "/records", tab=TAB, values={**NEW, **values})
        assert response.status_code == 422 and label in response.json()["detail"]["message"], values
    assert _records(client, ADMIN).json()["total"] == 3
    assert _post(client, ADMIN, "/records", tab=TAB, values=NEW).status_code == 200


def test_valor_gravado_que_saiu_da_lista_nao_se_perde(client, factory):
    _change_config(factory, lambda config: config["additional_fields"].__setitem__(1, {
        "key": DEPT, "label": "Departamento", "field_type": "list", "list_source_type": "manual",
        "manual_list_items": ["Novo"]}))
    louvor = factory.ids["louvor"]
    assert _by_key(_post(client, ADMIN, "/form", record_id=louvor))[DEPT]["options"] == ["Novo", "Louvor"]
    assert _post(client, ADMIN, f"/records/{louvor}", values={ROOM: "Sala K"}).status_code == 200
    assert _values(factory, louvor)[DEPT] == "Louvor"


def test_o_que_o_app_nao_desenha_nao_se_apaga(client, factory):
    rows = json.dumps([{"nome": "Santo", "tom": "D"}])
    items = json.dumps([{NOTE: "a"}, {NOTE: "b"}])

    def change(config):
        config["additional_fields"][4].update(field_type="rows", row_fields=[{"key": "nome"}, {"key": "tom"}])
        config["subsequent_fields"] = []
        config["process_quantity_fields"] = [{
            "key": "grupo_1", "label": "Grupo", "mode": "multiply", "max_items": 5, "header_key": TAB,
            "repeated_field_keys": [NOTE]}]

    _change_config(factory, change)
    with factory() as session:
        record_id = create_process_record(
            session, entity_id=1, menu_key=MENU, section_key=TAB, created_by_user_id=ADMIN,
            values={**NEW, REASON: rows, "grupo_1": items})
        session.commit()
    fields = _by_key(_post(client, ADMIN, "/form", record_id=record_id))
    assert (fields[REASON]["supported"], fields[REASON]["editable"], fields[REASON]["value"]) == (False, False, "")
    assert _post(client, ADMIN, f"/records/{record_id}", values={ROOM: "Sala E"}).status_code == 200
    after = _values(factory, record_id)
    assert after[ROOM] == "Sala E" and json.loads(after[REASON]) == json.loads(rows)
    assert json.loads(after["grupo_1"]) == json.loads(items)


def test_obrigatorio_que_o_app_nao_desenha_manda_para_o_site(client, factory):
    def change(config):
        config["additional_fields"][4].update(field_type="rows", row_fields=[{"key": "nome"}], is_required=True)
        config["subsequent_fields"] = []

    _change_config(factory, change)
    assert _post(client, ADMIN, "/form", tab=TAB).json()["site_only"] is True
    response = _post(client, ADMIN, "/records", tab=TAB, values=NEW)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "SO_NO_SITE"


def test_acoes_desligadas_no_processo_valem_no_app(client, factory):
    _change_config(factory, lambda config: config.update(list_actions_off={TAB: ["editar", "eliminar"]}))
    louvor = factory.ids["louvor"]
    headers = _auth(_login(client, ADMIN).json())
    assert "editar" not in client.get(f"{API}/menus/{MENU}/records/{louvor}", headers=headers).json()["actions"]
    assert _post(client, ADMIN, f"/records/{louvor}", values={ROOM: "X"}).status_code == 403


def test_gravar_so_na_entidade_do_token(client, factory):
    assert _post(client, OUTRA, f"/records/{factory.ids['louvor']}", values={ROOM: "X"}).status_code == 404
    assert _post(client, ADMIN, f"/records/{factory.ids['outra']}", values={ROOM: "X"}).status_code == 404


def test_pedidos_de_gravacao_invalidos(client, factory):
    path = f"/records/{factory.ids['louvor']}"
    for body in ({}, {"values": None}, {"values": {ROOM: ["a"]}}, {"values": {ROOM: "x" * 20001}},
                 {"values": {f"k{n}": "" for n in range(301)}}):
        assert _post(client, ADMIN, path, **body).status_code == 422
    assert _post(client, ADMIN, f"{path}/state", state="apagado").status_code == 422


def test_minhas_escalas_so_se_responde(client, factory, monkeypatch):
    mine_menu, person, answer = "minhas_x", "custom_quem", "custom_resposta"
    fields = [
        {"key": TAB, "label": "Registo", "field_type": "header"},
        {"key": person, "label": "Pessoa", "field_type": "text"},
        {"key": DAY, "label": "Data", "field_type": "date"},
        {"key": answer, "label": "Presença", "field_type": "list", "list_source_type": "manual",
         "manual_list_items": ["Sim", "Não posso"]},
    ]
    keys = [field["key"] for field in fields[1:]]
    config = _config(
        **ON, additional_fields=fields, visible_fields=keys, process_visible_fields=keys, subsequent_fields=[],
        visible_field_headers={key: TAB for key in keys},
        process_visible_field_rows=[{"field_key": key, "header_key": TAB} for key in keys],
        own_records_view={"menu": MENU, "person": person, "date": DAY, "answer": answer})
    with factory() as session:
        session.add(SidebarMenuSetting(
            entity_id=1, menu_key=mine_menu, menu_label="Minhas escalas", menu_config=json.dumps(config)))
        ids = [create_process_record(
            session, entity_id=1, menu_key=MENU, section_key=TAB, created_by_user_id=ADMIN,
            values={person: name, DAY: "2099-01-10", NOTE: "segredo"}) for name in ("Colaborador Teste", "Líder Teste")]
        session.commit()
    profile = {**PROFILES[0], "key": "p_minhas", "menu_origin": mine_menu, "authorization_level": "v2:exibir,editar",
               "objeto": ",".join(f"{mine_menu}.{key}" for key in keys)}
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows",
                        lambda self, s, context=None: [*PROFILES, profile])
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: [
        {**FUNCTIONS[0], "authorization_profiles": ["p_col", "p_minhas"]}, *FUNCTIONS[1:]])
    headers = _auth(_login(client, COLABORADOR).json())
    base = f"{API}/menus/{mine_menu}"

    def call(path, **body):
        return client.post(f"{base}{path}", headers=headers, json=body)

    page = client.get(f"{base}/records", headers=headers).json()
    assert [record["id"] for record in page["records"]] == ids[:1] and page["create_tabs"] == []
    assert client.get(f"{base}/records/{ids[0]}", headers=headers).json()["actions"] == ["responder"]
    form = _by_key(call("/form", record_id=ids[0]))
    assert [key for key, field in form.items() if field["editable"]] == [answer]
    assert form[answer]["options"] == ["Sim", "Não posso"]
    assert call(f"/records/{ids[0]}", values={answer: "Sim"}).status_code == 200
    # A resposta fica no registo de origem e nada mais muda.
    assert _values(factory, ids[0]) == {person: "Colaborador Teste", DAY: "2099-01-10", NOTE: "segredo", answer: "Sim"}
    for path, body, status in (
        (f"/records/{ids[0]}", {"values": {DAY: "2099-02-02"}}, 422),
        (f"/records/{ids[0]}", {"values": {answer: "Talvez"}}, 422),
        (f"/records/{ids[1]}", {"values": {answer: "Sim"}}, 404),
        (f"/records/{ids[0]}/state", {"state": "inativo"}, 403), (f"/records/{ids[0]}/delete", {}, 403),
        ("/records", {"tab": TAB, "values": {answer: "Sim"}}, 403),
    ):
        assert call(path, **body).status_code == status, (path, body)
    assert answer not in _values(factory, ids[1])


def test_app_ordena_os_menus_az_e_ignora_a_ordem_manual_do_app():
    from appgenesis.services.mobile_views import _app_menu_settings

    def menu(key, label, order):
        return {"key": key, "label": label, "menu_config": {"mobile_app": {"enabled": True, "order": order}}}

    processes = {
        "visible_sidebar_menu_keys": ["agenda", "ausencias", "contatos", "home"],
        "menu_context": {"sidebar_menu_settings": [
            menu("home", "Home", 1), menu("contatos", "contatos", 2),
            menu("agenda", "Agenda", 9), menu("ausencias", "Ausências", 3),
        ]},
    }
    assert [row["key"] for row in _app_menu_settings(processes)] == ["agenda", "ausencias", "contatos", "home"]
