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
    return {"key": key, "status": "ativo", "menu_origin": menu, "objeto": objeto,
            "authorization_level": autorizacao}


def test_objeto_define_niveis_de_visualizacao_e_edicao_sem_modo_proprio(monkeypatch):
    rows = [_profile("lider", "membresia.custom_departamento,membresia.custom_nome:v")]
    monkeypatch.setattr(access_filter, "_user_functions_v1", lambda *a, **k: (False, True, set()))
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda *a, **k: rows)
    levels = access_filter.object_field_levels_v1(
        _FakeSession(), entity_id=1, user_id=7, menu_key="membresia"
    )
    assert levels == {"custom_departamento": True, "custom_nome": False}


def test_contactos_aplica_somente_nivel_de_edicao():
    setting = {
        "key": "membresia",
        "process_additional_fields": [{"key": "custom_departamento", "field_type": "list"}],
        "process_visible_field_rows": [
            {"field_key": "custom_departamento"},
            {"field_key": "custom_nome"},
        ],
    }
    mark_contactos_readonly_fields(
        setting, [{"key": "custom_morada", "field_type": "text"}],
        {"custom_departamento": True, "custom_nome": False},
    )
    by_key = {item["field_key"]: item for item in setting["process_visible_field_rows"]}
    assert "object_readonly" not in by_key["custom_departamento"]
    assert by_key["custom_nome"]["object_readonly"] is True
