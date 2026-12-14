# Objeto do perfil na Contactos: ":p" = alterar, exceto no proprio registo.
import pytest

from appgenesis.services import access_filter
from appgenesis.services.contactos_view import mark_contactos_readonly_fields


class _FakeResult:
    def scalar_one_or_none(self):
        return None

    def scalar(self):
        return None


class _FakeSession:
    def execute(self, *_args, **_kwargs):
        return _FakeResult()


def _profile(key, objeto, autorizacao="v2:exibir,editar", menu="membresia"):
    return {"key": key, "status": "ativo", "menu_origin": menu, "objeto": objeto, "authorization_level": autorizacao}


@pytest.fixture
def profiles(monkeypatch):
    state = {"rows": []}
    monkeypatch.setattr(access_filter, "_user_functions_v1", lambda *a, **k: (False, True, set()))
    monkeypatch.setattr(
        access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, session, context: state["rows"]
    )
    return state


def test_perfil_p_alterar_so_fora_do_proprio_registo(profiles):
    profiles["rows"] = [_profile("lider", "membresia.custom_departamento:p,membresia.custom_nome")]
    modes = access_filter.object_field_modes_v1(_FakeSession(), entity_id=1, user_id=7, menu_key="membresia")
    assert modes["custom_departamento"] == frozenset({"own"})
    assert modes["custom_nome"] == frozenset({"edit"})
    assert access_filter.own_readonly_field_keys_v1(_FakeSession(), entity_id=1, user_id=7, menu_key="membresia") == {
        "custom_departamento"
    }
    levels = access_filter.object_field_levels_v1(_FakeSession(), entity_id=1, user_id=7, menu_key="membresia")
    assert levels == {"custom_departamento": True, "custom_nome": True}


def test_alterar_livre_ganha_sobre_p(profiles):
    profiles["rows"] = [
        _profile("lider", "membresia.custom_departamento:p"),
        _profile("gestao", "membresia.custom_departamento"),
    ]
    assert access_filter.own_readonly_field_keys_v1(_FakeSession(), entity_id=1, user_id=7, menu_key="membresia") == set()


def test_visualizar_continua_so_visualizar(profiles):
    profiles["rows"] = [_profile("ver", "membresia.custom_nome:v", autorizacao="v2:exibir,editar")]
    levels = access_filter.object_field_levels_v1(_FakeSession(), entity_id=1, user_id=7, menu_key="membresia")
    assert levels == {"custom_nome": False}


def test_sem_restricao_devolve_none(profiles):
    profiles["rows"] = []
    assert access_filter.object_field_modes_v1(_FakeSession(), entity_id=1, user_id=7, menu_key="membresia") is None


def test_contactos_com_modos_so_deixa_editar_o_permitido():
    setting = {
        "key": "membresia",
        "process_additional_fields": [{"key": "custom_departamento", "field_type": "list"}],
        "process_visible_field_rows": [
            {"field_key": "custom_departamento"},
            {"field_key": "custom_nome"},
        ],
    }
    modes = {"custom_departamento": frozenset({"own"})}
    mark_contactos_readonly_fields(setting, [{"key": "custom_morada", "field_type": "text"}], modes)
    by_key = {item["field_key"]: item for item in setting["process_visible_field_rows"]}
    assert "object_readonly" not in by_key["custom_departamento"]
    assert by_key["custom_nome"]["object_readonly"] is True
