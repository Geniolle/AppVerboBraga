from __future__ import annotations

from types import SimpleNamespace

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models.department import Department
from appgenesis.models.sidebar_menu_setting import SidebarMenuSetting

from appgenesis.admin_subprocesses.registry import FUNCTIONS_ADMIN_CONFIG
from appgenesis.admin_subprocesses.rotulos import (
    ALL_DEPARTMENTS_LABEL_KEY, ALL_ROLES_LABEL_KEY, PROFILE_GROUP_KEY, ROTULOS_KEY, parse_rotulos_form_v1, save_rotulos_v1,
)
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    ALL_DEPARTMENTS_VALUE,
    ALL_ROLES_VALUE,
    FunctionsAdminRepository,
    build_function_key,
    normalize_profile_keys,
    organization_options,
)

ALLOWED = ["teste_autorizacao", "teste_menu_origem"]
CONTEXT = {"entity_id": 1, "entity_number": "1000", "allowed_profile_keys": ALLOWED}


# ###################################################################################
# (1) Catálogos reais com armazenamento de perfis isolado
# ###################################################################################
@pytest.fixture
def organization():
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        Department.__table__.create(engine)
        SidebarMenuSetting.__table__.create(engine)
        for identifier in range(1, 5):
            db.add(Department(id=identifier, name=f"Departamento {identifier}",
                              entity_id=2 if identifier == 3 else 1, is_active=identifier != 4))
        for entity in (1, 2):
            db.add(SidebarMenuSetting(id=entity, entity_id=entity, menu_key="membresia", menu_label="Contactos",
                                      menu_config=json.dumps({
                "process_quantity_fields": [{"key": "departamento_cargo", "repeated_field_keys": ["a", "b"]}],
                "additional_fields": [{"key": "b", "field_type": "list", "manual_list_key": "funcao",
                                       "manual_list_items": ["Beta", "Alfa"]}],
            })))
        config = {ROTULOS_KEY: {PROFILE_GROUP_KEY: {ALL_ROLES_LABEL_KEY: "Todos", ALL_DEPARTMENTS_LABEL_KEY: "Todos os departamentos"}}}
        db.add(SidebarMenuSetting(entity_id=1, menu_key="administrativo", menu_label="Admin",
                                  menu_config=json.dumps(config)))
        db.flush()
        session = _FakeSession({1: config})
        session.scalar = db.scalar
        yield db, session


def test_profile_organization_round_trip(organization):
    db, session = organization
    repo = _repo()
    assert organization_options(db, 1)["department_id"] == (
        ("", "—"), (ALL_DEPARTMENTS_VALUE, "Todos os departamentos"),
        ("1", "Departamento 1"), ("2", "Departamento 2"),
    )
    db.add(Department(id=5, entity_id=1, name="Novo", is_active=True))
    assert ("5", "Novo") in organization_options(db, 1)["department_id"]
    _, (first, a), (second, b), wildcard = organization_options(db, 1)["role_id"]
    assert wildcard == (ALL_ROLES_VALUE, "Todos")
    assert (a, b) == ("Alfa", "Beta")
    payload = dict(_payload(), department_id="1", role_id=second)
    ok, _, key = repo.save_row(session, payload, context=CONTEXT)
    assert ok
    rows = _stored(session)
    assert (rows[0]["department_id"], rows[0]["role_id"]) == (1, second)
    rows[0]["user_ids"] = [7]
    session.data[(1, "administrativo", "authorization_functions")] = json.dumps(rows)
    for department, role in (("5", ALL_ROLES_VALUE), ("5", first), ("", second), ("", "")):
        payload.update(department_id=department, role_id=role)
        assert repo.save_row(session, payload, context=CONTEXT, edit_key=key)[0]
        row = _repo().get_for_edit(session, key, CONTEXT)
        assert row["user_ids"] == [7]
        assert (row["department_id"], row["role_id"]) == (department, role)
        assert (row["values"]["department_id"], row["values"]["role_id"]) == (department, role)


def test_all_roles_is_configured_per_entity_and_revalidated_on_save(organization):
    db, session = organization
    name = f"rotulo::{PROFILE_GROUP_KEY}::{ALL_ROLES_LABEL_KEY}"
    assert ALL_ROLES_VALUE not in dict(organization_options(db, 2)["role_id"])
    payload = dict(_payload(), department_id="1", role_id=ALL_ROLES_VALUE)
    for label in ("Qualquer cargo", "   "):
        labels = parse_rotulos_form_v1({name: label}, [FUNCTIONS_ADMIN_CONFIG])
        save_rotulos_v1(db, 1, labels)
        save_rotulos_v1(session, 1, labels)
        assert dict(organization_options(db, 1)["role_id"]).get(ALL_ROLES_VALUE, "") == label.strip()
        assert _repo().save_row(session, payload, context=CONTEXT)[0] == bool(label.strip())
    assert len(_stored(session)) == 1


def test_all_roles_requires_an_active_department_of_the_same_entity(organization):
    _, session = organization
    repo = _repo()
    payload = dict(_payload(), role_id=ALL_ROLES_VALUE)
    for department in ("", "3", "4"):
        assert not repo.save_row(session, dict(payload, department_id=department), context=CONTEXT)[0]
    assert not session.data
    ok, _, key = repo.save_row(session, dict(payload, department_id="1"), context=CONTEXT)
    assert ok
    before = _stored(session)
    assert before[0]["role_id"] == ALL_ROLES_VALUE
    assert not before[0].get("user_ids")
    assert not repo.save_row(session, dict(_payload(), department_id=""), context=CONTEXT, edit_key=key)[0]
    assert _stored(session) == before


def test_rename_keeps_existing_profile_and_never_reuses_removed_id(organization, monkeypatch):
    from appgenesis.services.process_settings import additional_field_service as service

    db, session = organization
    monkeypatch.setattr(service, "ensure_sidebar_menu_settings_defaults", lambda _: None)
    monkeypatch.setattr(service, "_menu_exists", lambda *_: True)
    monkeypatch.setattr(service, "menu_row_entity_id_v1", lambda *_: 1)
    monkeypatch.setattr(service, "_load_menu_config", lambda *_: json.loads(db.get(SidebarMenuSetting, 1).menu_config))
    setting = db.get(SidebarMenuSetting, 1)
    setting.menu_config = setting.menu_config.replace('"b"', '"custom_funcao"')
    config = json.loads(setting.menu_config)
    config["additional_fields"][0]["label"] = "Cargo"
    setting.menu_config = json.dumps(config)
    original = organization_options(db, 1)["role_id"][1][0]
    ok, _, key = _repo().save_row(session, dict(_payload(), role_id=original), context=CONTEXT)
    assert ok
    before = _stored(session)

    def save(csv):
        return service.update_sidebar_menu_additional_fields_v4(db, "membresia", [{
            "key": "custom_funcao", "label": "Cargo", "field_type": "list",
            "manual_list_key": "", "manual_list_items": csv,
        }])[0]

    assert save("Beta, Novo")
    assert save("Outro, Beta")
    assert (original, "Outro") in organization_options(db, 1)["role_id"]
    assert _repo().get_for_edit(session, key, CONTEXT)["role_id"] == original
    assert _stored(session) == before
    assert not save("Dois, Três")
    assert save("Beta")
    assert save("Beta, Alfa")
    assert original not in dict(organization_options(db, 1)["role_id"])


def test_shared_role_list_rename_keeps_identity():
    from appgenesis.services.process_settings.role_choices import preserve_role_choices, role_options

    config = {
        "process_quantity_fields": [{"read_only_source": "contactos_departamentos", "repeated_field_keys": ["a", "b"]}],
        "additional_fields": [{"key": "b", "field_type": "list", "list_key": "origem"}],
        "process_lists": [{"key": "origem", "items": ["Inicial"]}],
    }
    original = next(iter(role_options("meu_perfil", config, 1)))
    lists = [{"key": "origem", "items": ["Final"]}]
    assert preserve_role_choices("meu_perfil", config, process_lists=lists)
    config["process_lists"] = lists
    assert role_options("meu_perfil", config, 1) == {original: "Final"}
    assert original not in role_options("meu_perfil", config, 2)


def test_role_choices_follow_current_entity_and_manual_list(organization):
    db, session = organization
    original = organization_options(db, 1)["role_id"]
    foreign = organization_options(db, 2)["role_id"][1][0]
    setting = db.get(SidebarMenuSetting, 1)
    config = json.loads(setting.menu_config)
    field = config["additional_fields"][0]
    del field["manual_list_items"]
    field["manual_list_key"] = "outra"
    config["process_lists"] = [{"key": "outra", "items": ["Alfa", "Novo"]}]
    setting.menu_config = json.dumps(config)
    assert [label for _, label in organization_options(db, 1)["role_id"]] == ["—", "Alfa", "Novo", "Todos"]
    field["manual_list_key"] = "funcao"
    field["manual_list_items"] = ["Alfa", "Novo"]
    setting.menu_config = json.dumps(config)
    assert organization_options(db, 1)["role_id"][1] == original[1]
    for value in (foreign, original[2][0], "Alfa"):
        assert _repo().save_row(session, dict(_payload(), role_id=value), context=CONTEXT)[1] == "invalid_organization"
    setting.is_active = False
    assert organization_options(db, 1)["role_id"] == (("", "—"), (ALL_ROLES_VALUE, "Todos"))


@pytest.mark.parametrize("field", ["department_id", "role_id"])
@pytest.mark.parametrize("invalid", ["3", "4", "999", "0", "abc", "999999999999"])
def test_reject_invalid_inactive_or_foreign_option(organization, field, invalid):
    _, session = organization
    result = _repo().save_row(session, {**_payload(), field: invalid}, context=CONTEXT)
    assert result == (False, "invalid_organization", "")
    assert not session.data


class _Result:
    def __init__(self, row, rowcount: int = 1):
        self._row = row
        self.rowcount = rowcount

    def fetchone(self):
        return self._row

    def scalar_one_or_none(self):
        return self._row[0] if self._row else None

    def all(self):
        return list(self._row or [])


class _FakeSession:
    """Simula sidebar_menu_settings (linha 'administrativo' por entity_id) e entity_menu_data."""

    def __init__(self, menu_configs: dict):
        self.menus = {entity_id: json.dumps(config) for entity_id, config in menu_configs.items()}
        self.data: dict[tuple, str] = {}

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        entity_id = params.get("entity_id")
        if "entity_menu_data" in sql and "entity_ids" in sql:
            # Leitura em lote (entidade ativa + owner): uma linha por entidade gravada.
            rows = []
            for eid in params.get("entity_ids", []):
                key = (eid, params.get("menu_key"), params.get("data_key"))
                if key in self.data:
                    rows.append(SimpleNamespace(entity_id=eid, data=self.data[key]))
            return _Result(rows)
        if "entity_menu_data" in sql:
            key = (entity_id, params.get("menu_key"), params.get("data_key"))
            if sql.strip().upper().startswith(("INSERT", "UPDATE")):
                self.data[key] = params["data"]
                return _Result(None, rowcount=1)
            return _Result((self.data[key],)) if key in self.data else _Result(None)
        if "SELECT 1" in sql:
            return _Result((1,)) if self.menus else _Result(None)
        if sql.strip().upper().startswith("UPDATE"):
            if entity_id not in self.menus:
                return _Result(None, rowcount=0)
            self.menus[entity_id] = params["menu_config"]
            return _Result(None, rowcount=1)
        if entity_id not in self.menus:
            return _Result(None)
        return _Result((self.menus[entity_id],))


def _repo() -> FunctionsAdminRepository:
    return FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG)


def _stored(session: _FakeSession, entity_id: int = 1) -> list:
    return json.loads(session.data[(entity_id, "administrativo", "authorization_functions")])


def _payload(label: str = "Diretor", status: str = "ativo", profiles=None) -> dict:
    return {
        "label": label,
        "system_profile": "default",
        "status": status,
        "visibility_scope_mode": "all",
        "authorization_profiles": ["teste_autorizacao"] if profiles is None else profiles,
    }


def test_build_function_key_normalizes_label():
    assert build_function_key("Coordenador de Secretaria") == "coordenador_de_secretaria"
    assert build_function_key("   ") == "funcao"


def test_normalize_profile_keys_strips_and_drops_empty():
    assert normalize_profile_keys([" Teste_Autorizacao ", "", None]) == ["teste_autorizacao"]
    assert normalize_profile_keys(["  A ", "", "b"]) == ["a", "b"]
    assert normalize_profile_keys("unico") == ["unico"]
    assert normalize_profile_keys(None) == []


def test_save_creates_active_function_with_profiles():
    session = _FakeSession({1: {}})
    repo = _repo()

    ok, reason, key = repo.save_row(
        session,
        _payload("Coordenador de Secretaria", profiles=["teste_autorizacao", "teste_menu_origem"]),
        context=CONTEXT,
    )

    assert (ok, reason, key) == (True, "saved", "coordenador_de_secretaria")
    rows = repo.list_rows(session, {"entity_id": 1})
    assert len(rows) == 1
    assert rows[0]["label"] == "Coordenador de Secretaria"
    assert rows[0]["status"] == "ativo"
    assert rows[0]["entity_number"] == "1000"
    assert rows[0]["authorization_profiles"] == ["teste_autorizacao", "teste_menu_origem"]
    assert rows[0]["values"]["authorization_profiles"] == ["teste_autorizacao", "teste_menu_origem"]


def test_save_requires_label():
    ok, reason, _ = _repo().save_row(_FakeSession({1: {}}), _payload(label="  "), context=CONTEXT)
    assert (ok, reason) == (False, "label_required")


def test_save_requires_at_least_one_profile():
    ok, reason, _ = _repo().save_row(_FakeSession({1: {}}), _payload(profiles=[""]), context=CONTEXT)
    assert (ok, reason) == (False, "profile_required")


def test_save_refuses_duplicate_profiles():
    ok, reason, _ = _repo().save_row(
        _FakeSession({1: {}}),
        _payload(profiles=["teste_autorizacao", "teste_autorizacao"]),
        context=CONTEXT,
    )
    assert (ok, reason) == (False, "profile_duplicate")


def test_save_refuses_profile_not_active_or_unknown():
    ok, reason, _ = _repo().save_row(
        _FakeSession({1: {}}),
        _payload(profiles=["perfil_inativo"]),
        context=CONTEXT,
    )
    assert (ok, reason) == (False, "profile_not_found")


def test_save_edit_updates_existing_row():
    session = _FakeSession({1: {}})
    repo = _repo()
    repo.save_row(session, _payload("Diretor", "ativo"), context=CONTEXT)

    ok, reason, key = repo.save_row(
        session,
        _payload("Diretor Geral", "inativo", profiles=["teste_menu_origem"]) | {"visibility_scope_mode": "owner"},
        context=CONTEXT,
        edit_key="diretor",
    )

    assert (ok, reason, key) == (True, "saved", "diretor")
    row = repo.get_for_edit(session, "diretor", CONTEXT)
    assert row["label"] == "Diretor Geral"
    assert row["status"] == "inativo"
    assert row["visibility_scope_label"] == "Owner"
    assert row["authorization_profiles"] == ["teste_menu_origem"]


def test_save_edit_unknown_key_returns_not_found():
    ok, reason, _ = _repo().save_row(_FakeSession({1: {}}), _payload(), context=CONTEXT, edit_key="nao_existe")
    assert (ok, reason) == (False, "not_found")


def test_delete_refuses_active_function():
    session = _FakeSession({1: {}})
    repo = _repo()
    repo.save_row(session, _payload("Diretor", "ativo"), context=CONTEXT)

    assert repo.delete_row(session, "diretor", {"entity_id": 1}) == (False, "active_function")
    assert len(repo.list_rows(session, {"entity_id": 1})) == 1


def test_delete_removes_inactive_function():
    session = _FakeSession({1: {}})
    repo = _repo()
    repo.save_row(session, _payload("Diretor", "inativo"), context=CONTEXT)

    assert repo.delete_row(session, "diretor", {"entity_id": 1}) == (True, "deleted")
    assert repo.list_rows(session) == []


def test_save_does_not_touch_shared_menu_config():
    session = _FakeSession({1: {"sidebar_sections": [{"key": "x"}]}})
    before = session.menus[1]
    _repo().save_row(session, _payload("Diretor"), context=CONTEXT)
    assert session.menus[1] == before


def test_save_all_profiles_stores_marker():
    session = _FakeSession({1: {}})
    repo = _repo()
    ok, reason, key = repo.save_row(session, _payload("Diretor", profiles=["__all__"]), context=CONTEXT)
    assert (ok, reason, key) == (True, "saved", "diretor")
    assert repo.get_for_edit(session, "diretor", CONTEXT)["authorization_profiles"] == ["__all__"]


def test_save_all_profiles_cannot_mix_with_specific_profiles():
    ok, reason, _ = _repo().save_row(
        _FakeSession({1: {}}),
        _payload(profiles=["__all__", "teste_autorizacao"]),
        context=CONTEXT,
    )
    assert (ok, reason) == (False, "profile_all_exclusive")


def test_functions_are_isolated_per_entity():
    session = _FakeSession({1: {}, 2: {}})
    repo = _repo()
    repo.save_row(session, _payload("Diretor"), context=CONTEXT)

    assert len(repo.list_rows(session, {"entity_id": 1})) == 1
    assert repo.list_rows(session, {"entity_id": 2}) == []
    assert repo.delete_row(session, "diretor", context={"entity_id": 2}) == (False, "not_found")


def test_no_entity_means_no_functions_and_no_write():
    session = _FakeSession({1: {}})
    repo = _repo()
    assert repo.list_rows(session, {}) == []
    ok, reason, _ = repo.save_row(session, _payload("Diretor"), context={"allowed_profile_keys": ALLOWED})
    assert (ok, reason) == (False, "menu_not_found")


def test_save_without_administrativo_row_is_refused():
    session = _FakeSession({})
    ok, reason, _ = _repo().save_row(session, _payload("Diretor"), context=CONTEXT)
    assert (ok, reason) == (False, "menu_not_found")


def test_save_requires_system_profile():
    payload = _payload("Diretor")
    payload["system_profile"] = ""
    ok, reason, _ = _repo().save_row(_FakeSession({1: {}}), payload, context=CONTEXT)
    assert (ok, reason) == (False, "system_profile_required")


def test_saved_function_exposes_system_profile_label():
    session = _FakeSession({1: {}})
    payload = _payload("Diretor")
    payload["system_profile"] = "legado"
    ok, _reason, key = _repo().save_row(session, payload, context=CONTEXT)
    assert ok is True
    # O rotulo vem da lista Perfis no sistema (sem lista, mostra a chave interna).
    row = next(r for r in _repo().list_rows(session, context=CONTEXT, with_labels=True) if r["key"] == key)
    assert row["system_profile"] == "legado"
    assert row["system_profile_label"] == "legado"
    assert _repo()._build_row(
        {"system_profile": "legado", "label": "Diretor", "key": key}, {"legado": "Legado"}
    )["system_profile_label"] == "Legado"


def test_save_refuses_admin_system_profile():
    # O Admin (owner) nao passa pelo filtro de acesso: uma funcao com esse perfil nunca seria usada.
    payload = _payload("Diretor")
    payload["system_profile"] = "owner"
    ok, reason, _ = _repo().save_row(_FakeSession({1: {}}), payload, context=CONTEXT)
    assert (ok, reason) == (False, "system_profile_admin_not_allowed")






# Funcoes atribuidas diretamente ao utilizador (ficha do utilizador).
def _session_with_functions() -> _FakeSession:
    from appgenesis.admin_subprocesses.repositories.functions_repository import _store_functions

    session = _FakeSession({1: {}})
    _store_functions(session, {"entity_id": 1}, {}, [
        {"key": "user", "label": "USER", "system_profile": "default", "status": "ativo", "authorization_profiles": ["home"]},
        {"key": "legado", "label": "LEGADO", "system_profile": "legado", "status": "ativo", "authorization_profiles": ["administrativo"], "user_ids": [7]},
        {"key": "antiga", "label": "ANTIGA", "system_profile": "default", "status": "inativo", "authorization_profiles": ["home"]},
    ])
    return session


def test_assignable_functions_are_the_active_ones_of_the_entity():
    from appgenesis.admin_subprocesses.repositories.functions_repository import list_assignable_functions_v1

    session = _session_with_functions()
    assert list_assignable_functions_v1(session, 1) == [("user", "USER"), ("legado", "LEGADO")]
    # Admin de entidade (nao owner) so atribui funcoes de membros.
    assert list_assignable_functions_v1(session, 1, member_profiles_only=True) == [("user", "USER")]
    assert list_assignable_functions_v1(session, None) == []


def test_set_user_functions_adds_and_removes_only_allowed_keys():
    from appgenesis.admin_subprocesses.repositories.functions_repository import (
        get_user_function_keys_v1,
        set_user_function_keys_v1,
    )

    session = _session_with_functions()
    assert get_user_function_keys_v1(session, 1, 7) == ["legado"]

    # Admin de entidade so ve "user": atribui-a e NAO retira "legado", que nao pode gerir.
    assert set_user_function_keys_v1(session, 1, 7, ["user"], allowed_keys=["user"]) == (True, "saved")
    assert sorted(get_user_function_keys_v1(session, 1, 7)) == ["legado", "user"]

    # Owner gere ambas: ficar so com "user" retira "legado".
    assert set_user_function_keys_v1(session, 1, 7, ["user"], allowed_keys=["user", "legado"]) == (True, "saved")
    assert get_user_function_keys_v1(session, 1, 7) == ["user"]
    assert set_user_function_keys_v1(session, 1, 7, ["user"], allowed_keys=["user", "legado"]) == (True, "unchanged")


def test_set_user_functions_refuses_unknown_or_duplicate_keys():
    from appgenesis.admin_subprocesses.repositories.functions_repository import set_user_function_keys_v1

    session = _session_with_functions()
    assert set_user_function_keys_v1(session, 1, 7, ["legado"], allowed_keys=["user"]) == (False, "function_not_allowed")
    assert set_user_function_keys_v1(session, 1, 7, ["user", "user"], allowed_keys=["user"]) == (False, "function_duplicate")


def test_function_rows_keep_assigned_users_when_function_is_edited():
    session = _session_with_functions()
    ok, _reason, _key = _repo().save_row(
        session,
        {"label": "LEGADO", "system_profile": "legado", "status": "ativo", "visibility_scope_mode": "all", "authorization_profiles": ["teste_autorizacao"]},
        context=CONTEXT,
        edit_key="legado",
    )
    assert ok is True
    row = next(r for r in _repo().list_rows(session, context=CONTEXT) if r["key"] == "legado")
    assert row["user_ids"] == [7]


def test_user_functions_block_has_no_all_profiles_option():
    from pathlib import Path

    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parents[1] / "templates")))
    macro = env.get_template("macros/admin_subprocess.html").module.render_admin_subprocess_profile_multi
    field = {"key": "user_functions", "input_name": "user_function_keys", "label": "Funções administrativas",
             "required": False, "css_class": "", "options": [("user", "USER"), ("legado", "LEGADO")]}
    html = str(macro(field, ["legado"], all_option=False, item_label="função"))

    assert "Todos os perfis" not in html
    assert 'name="user_function_keys"' in html
    assert 'value="legado" selected' in html
    assert "Adicionar função" in html


def test_save_without_system_profile_field_keeps_stored_profile_on_edit():
    session = _session_with_functions()
    payload = {"label": "LEGADO", "status": "ativo", "visibility_scope_mode": "all", "authorization_profiles": ["teste_autorizacao"]}
    ok, _reason, _key = _repo().save_row(session, payload, context=CONTEXT, edit_key="legado")
    assert ok is True
    row = next(r for r in _repo().list_rows(session, context=CONTEXT) if r["key"] == "legado")
    assert row["system_profile"] == "legado"


def test_save_without_system_profile_field_defaults_to_user_on_create():
    session = _session_with_functions()
    payload = {"label": "Diretor", "status": "ativo", "visibility_scope_mode": "all", "authorization_profiles": ["teste_autorizacao"]}
    ok, _reason, key = _repo().save_row(session, payload, context=CONTEXT)
    assert ok is True
    row = next(r for r in _repo().list_rows(session, context=CONTEXT) if r["key"] == key)
    assert row["system_profile"] == "default"


def test_functions_form_has_system_profile_select_from_list():
    from appgenesis.admin_subprocesses.registry import FUNCTIONS_ADMIN_CONFIG
    from appgenesis.services.auth_profile_entity_scope import build_auth_profile_config_for_context_v1

    field = next(f for f in FUNCTIONS_ADMIN_CONFIG.fields if f.key == "system_profile")
    assert field.input_name == "functions_system_profile"
    assert field.field_type == "select"
    # Opcoes nao ficam no codigo: entram pela lista Perfis no sistema.
    assert field.options == ()
    adjusted = build_auth_profile_config_for_context_v1(
        FUNCTIONS_ADMIN_CONFIG,
        {"selected_entity_number": "1000"},
        system_profile_options=[("default", "User"), ("super_user", "Super User"), ("legado", "Legado")],
    )
    adjusted_field = next(f for f in adjusted.fields if f.key == "system_profile")
    assert [value for value, _label in adjusted_field.options] == ["default", "super_user", "legado"]


def test_select_with_stale_value_forces_a_new_choice():
    from pathlib import Path

    from jinja2 import Environment, FileSystemLoader

    from appgenesis.admin_subprocesses.models import AdminFieldConfig

    field = AdminFieldConfig(key="x", label="X", input_name="x", field_type="select", required=True,
                             options=(("a", "A"), ("b", "B")))
    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parents[1] / "templates")))
    macro = env.get_template("macros/admin_subprocess.html").module.render_admin_subprocess_field

    assert '<option value="" selected disabled hidden></option>' in str(macro(field, "zzz"))
    assert 'value="b"  selected' in str(macro(field, "b"))


# Funcoes do Owner (SISTEMA Default): visiveis e so de leitura nas entidades Legado.
def _session_with_owner_functions() -> _FakeSession:
    from appgenesis.admin_subprocesses.repositories.functions_repository import _store_functions

    session = _FakeSession({1: {}, 2: {}})
    _store_functions(session, {"entity_id": 2}, {}, [
        {"key": "dados_basicos", "label": "Dados Básicos", "system_profile": "default", "visibility_scope_mode": "all",
         "status": "ativo", "authorization_profiles": ["teste_autorizacao"], "base": True},
        {"key": "so_owner", "label": "Só Owner", "system_profile": "default", "visibility_scope_mode": "owner",
         "status": "ativo", "authorization_profiles": ["teste_autorizacao"]},
    ])
    _store_functions(session, {"entity_id": 1}, {}, [
        {"key": "user", "label": "USER", "system_profile": "default", "status": "ativo", "authorization_profiles": ["teste_autorizacao"]},
    ])
    return session


def _owner_is_2(monkeypatch):
    from appgenesis.admin_subprocesses.repositories import functions_repository as fr

    monkeypatch.setattr(fr, "owner_entity_id_v1", lambda session: 2)


def test_entity_sees_owner_default_functions_read_only(monkeypatch):
    _owner_is_2(monkeypatch)
    session = _session_with_owner_functions()
    rows = {r["key"]: r for r in _repo().list_rows(session, {"entity_id": 1})}
    assert "dados_basicos" in rows and "so_owner" not in rows
    assert rows["dados_basicos"]["inherited"] is True
    assert rows["dados_basicos"]["can_manage"] is False
    assert rows["dados_basicos"]["can_delete"] is False
    assert rows["dados_basicos"]["base"] is True
    assert rows["user"]["inherited"] is False


def test_inherited_functions_are_never_saved_into_the_entity(monkeypatch):
    _owner_is_2(monkeypatch)
    session = _session_with_owner_functions()
    _repo().save_row(session, {"label": "Novo", "system_profile": "default", "status": "ativo",
                               "visibility_scope_mode": "all", "authorization_profiles": ["teste_autorizacao"]},
                     context=CONTEXT)
    stored_keys = [i["key"] for i in _stored(session, 1)]
    assert "dados_basicos" not in stored_keys


def test_inherited_or_base_function_cannot_be_edited_or_deleted_by_entity(monkeypatch):
    _owner_is_2(monkeypatch)
    session = _session_with_owner_functions()
    ok, reason, _ = _repo().save_row(session, _payload("Dados Básicos"), context=CONTEXT, edit_key="dados_basicos")
    assert (ok, reason) == (False, "owner_managed")
    assert _repo().delete_row(session, "dados_basicos", context=CONTEXT) == (False, "owner_managed")


def test_assignable_functions_exclude_automatic_and_owner_only(monkeypatch):
    from appgenesis.admin_subprocesses.repositories.functions_repository import list_assignable_functions_v1

    _owner_is_2(monkeypatch)
    session = _session_with_owner_functions()
    assert list_assignable_functions_v1(session, 1) == [("user", "USER")]


def test_owner_function_for_all_entities_is_assignable_and_saved_in_owner(monkeypatch):
    # Funcao criada pelo Owner para todas as entidades: aparece na ficha de qualquer entidade e a
    # atribuicao fica guardada na propria funcao (dados do Owner).
    from appgenesis.admin_subprocesses.repositories.functions_repository import (
        _load_functions,
        _store_functions,
        get_user_function_keys_v1,
        list_assignable_functions_v1,
        set_user_function_keys_v1,
    )

    _owner_is_2(monkeypatch)
    session = _session_with_owner_functions()
    _, owner_items = _load_functions(session, {"entity_id": 2})
    _store_functions(session, {"entity_id": 2}, {}, owner_items + [
        {"key": "admins_sistema", "label": "Administradores do sistema", "system_profile": "legado",
         "visibility_scope_mode": "all", "status": "ativo", "authorization_profiles": ["teste_autorizacao"]},
    ])
    options = list_assignable_functions_v1(session, 1)
    assert options == [("user", "USER"), ("admins_sistema", "Administradores do sistema")]
    allowed = [key for key, _ in options]

    assert set_user_function_keys_v1(session, 1, 4, ["user", "admins_sistema"], allowed_keys=allowed) == (True, "saved")
    assert get_user_function_keys_v1(session, 1, 4) == ["user", "admins_sistema"]
    _, owner_items = _load_functions(session, {"entity_id": 2})
    assert next(i for i in owner_items if i["key"] == "admins_sistema")["user_ids"] == [4]
    _, entity_items = _load_functions(session, {"entity_id": 1})
    assert [i["key"] for i in entity_items if not i.get("inherited")] == ["user"]

    assert set_user_function_keys_v1(session, 1, 4, ["user"], allowed_keys=allowed) == (True, "saved")
    assert get_user_function_keys_v1(session, 1, 4) == ["user"]


def test_base_functions_are_listed_for_the_entity(monkeypatch):
    from appgenesis.admin_subprocesses.repositories.functions_repository import list_base_functions_v1

    _owner_is_2(monkeypatch)
    session = _session_with_owner_functions()
    assert list_base_functions_v1(session, 1) == [("dados_basicos", "Dados Básicos")]


def test_user_functions_block_shows_automatic_function_first_and_locked():
    from pathlib import Path

    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parents[1] / "templates")))
    macro = env.get_template("macros/admin_subprocess.html").module.render_admin_subprocess_profile_multi
    field = {"key": "user_functions", "input_name": "user_function_keys", "label": "Funções administrativas",
             "required": False, "css_class": "", "options": [("user", "USER")]}
    html = str(macro(field, [], all_option=False, item_label="função", locked=[("dados_basicos", "Dados Básicos")]))

    assert html.index("Dados Básicos") < html.index("data-admin-profile-multi-rows")
    assert 'data-admin-profile-multi-locked="dados_basicos"' in html
    locked_row = html[html.index("data-admin-profile-multi-locked"):html.index("data-admin-profile-multi-rows")]
    assert "<select disabled" in locked_row and 'name="user_function_keys"' not in locked_row


def test_profile_multi_hides_label_when_title_is_outside():
    # Ficha do utilizador: o titulo vem no summary do <details>; o campo nao repete o label.
    from pathlib import Path

    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parents[1] / "templates")))
    macro = env.get_template("macros/admin_subprocess.html").module.render_admin_subprocess_profile_multi
    field = {"key": "user_functions", "input_name": "user_function_keys", "label": "Perfil de autorização",
             "required": False, "css_class": "", "options": [("user", "USER")]}

    assert "<label>Perfil de autorização</label>" in str(macro(field, [], all_option=False))
    hidden = str(macro(field, [], all_option=False, show_label=False))
    assert "<label>" not in hidden and 'name="user_function_keys"' in hidden


def test_unmanaged_assigned_functions_are_listed_read_only(monkeypatch):
    # LEGADO atribuida ao utilizador 4: um admin de entidade (so gere USER) ve-a bloqueada na ficha.
    from appgenesis.admin_subprocesses.repositories.functions_repository import (
        _store_functions,
        list_unmanaged_user_functions_v1,
    )

    _owner_is_2(monkeypatch)
    session = _FakeSession({1: {}, 2: {}})
    _store_functions(session, {"entity_id": 1}, {}, [
        {"key": "user", "label": "USER", "system_profile": "default", "status": "ativo", "user_ids": [4]},
        {"key": "legado", "label": "LEGADO", "system_profile": "legado", "status": "ativo", "user_ids": [4]},
        {"key": "off", "label": "Off", "system_profile": "legado", "status": "inativo", "user_ids": [4]},
        {"key": "outra", "label": "Outra", "system_profile": "legado", "status": "ativo", "user_ids": [9]},
    ])
    assert list_unmanaged_user_functions_v1(session, 1, 4, {"user"}) == [("legado", "LEGADO")]
    assert list_unmanaged_user_functions_v1(session, 1, 4, {"user", "legado"}) == []


def test_locked_row_shows_its_reason():
    from pathlib import Path

    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parents[1] / "templates")))
    macro = env.get_template("macros/admin_subprocess.html").module.render_admin_subprocess_profile_multi
    field = {"key": "user_functions", "input_name": "user_function_keys", "label": "Funções administrativas",
             "required": False, "css_class": "", "options": [("user", "USER")]}
    html = str(macro(field, [], all_option=False, item_label="função",
                     locked=[("legado", "LEGADO", "Só o administrador do sistema pode alterar")]))
    locked_row = html[html.index("data-admin-profile-multi-locked"):html.index("data-admin-profile-multi-rows")]
    assert "LEGADO" in locked_row and 'title="Só o administrador do sistema pode alterar"' in locked_row
    assert 'name="user_function_keys"' not in locked_row


def test_system_admins_tab_uses_owner_functions(monkeypatch):
    # Aba Administradores do sistema (Owner): a lista da ficha sao as funcoes da entidade Owner.
    from appgenesis.admin_subprocesses.repositories.functions_repository import user_functions_entity_id_v1

    _owner_is_2(monkeypatch)
    owner = {"can_manage_all_entities": True}
    assert user_functions_entity_id_v1(None, 1, admin_tab="admin_sistema", entity_permissions=owner) == 2
    assert user_functions_entity_id_v1(None, 1, admin_tab="utilizador", entity_permissions=owner) == 1
    assert user_functions_entity_id_v1(None, 1, admin_tab="admin_sistema", entity_permissions={}) == 1


def test_functions_delete_form_sends_the_key_the_handler_reads():
    # O formulario Eliminar envia a chave no campo que /users/functions/delete le (functions_key).
    import inspect

    from appgenesis.admin_subprocesses.registry import FUNCTIONS_ADMIN_CONFIG
    from appgenesis.routes.profile.handlers import admin_lists

    assert FUNCTIONS_ADMIN_CONFIG.action_form_key_field == "functions_key"
    assert 'submitted_form.get("functions_key")' in inspect.getsource(admin_lists.delete_authorization_function)


def test_lista_mostra_nome_de_departamento_e_cargo(monkeypatch):
    import appgenesis.admin_subprocesses.repositories.functions_repository as functions_repository

    monkeypatch.setattr(
        functions_repository,
        "organization_options",
        lambda _session, _entity_id: {
            "department_id": (("", "—"), ("7", "Crianças")),
            "role_id": (("", "—"), ("f1", "Líder")),
        },
    )
    rows = [{"key": "a", "department_id": "7", "role_id": "f1"}, {"key": "b"}]
    functions_repository._add_organization_labels_v1(object(), CONTEXT, rows)
    assert (rows[0]["department_label"], rows[0]["role_label"]) == ("Crianças", "Líder")
    assert (rows[1]["department_label"], rows[1]["role_label"]) == ("—", "—")


def test_registry_lista_tem_colunas_departamento_e_cargo():
    from appgenesis.admin_subprocesses.registry import _FUNCTIONS_ADMIN_COLUMNS

    labels = [(column.label, column.source) for column in _FUNCTIONS_ADMIN_COLUMNS]
    assert ("DEPARTAMENTO", "department_label") in labels
    assert ("CARGO", "role_label") in labels


def test_todos_os_departamentos_e_todos_os_cargos_gravam_sem_filtro(organization):
    db, session = organization
    db.add(SidebarMenuSetting(entity_id=1, menu_key="administrativo", menu_label="Admin", menu_config="{}"))
    repo = _repo()
    payload = dict(_payload(), department_id=ALL_DEPARTMENTS_VALUE, role_id=ALL_ROLES_VALUE)
    ok, _, key = repo.save_row(session, payload, context=CONTEXT)
    assert ok is True
    row = repo.get_for_edit(session, key, CONTEXT)
    assert (row["department_id"], row["role_id"]) == (ALL_DEPARTMENTS_VALUE, ALL_ROLES_VALUE)
