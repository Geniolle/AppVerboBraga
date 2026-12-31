"""Objeto de autorizacao por campo: Visualizar (ver) e Alterar (editar); "menu.campo:v" so visualizar."""

from appgenesis.admin_subprocesses.models import AdminFieldConfig
from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_CONFIG
from appgenesis.services import access_filter as af
from appgenesis.services.access_filter import object_field_levels_v1


class _S:
    def execute(self, *a, **k):
        class R:
            def scalar_one_or_none(self):
                return "default"

            def scalar(self):
                return 1001

        return R()


def _levels(monkeypatch, rows):
    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (False, {"musicas"}, {"musicas"}))
    monkeypatch.setattr(af, "_menu_section_by_key_v1", lambda *a, **k: {})

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return rows

    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Repo)
    return object_field_levels_v1(_S(), entity_id=1, user_id=4, menu_key="musicas")


def _row(objeto, authorization="v2:exibir,editar"):
    return {"key": "musicas", "status": "ativo", "menu_origin": "musicas", "authorization_level": authorization, "objeto": objeto}


def test_view_and_edit_token_is_editable(monkeypatch):
    assert _levels(monkeypatch, [_row("musicas.custom_url")]) == {"custom_url": True}


def test_view_only_token_is_read_only(monkeypatch):
    assert _levels(monkeypatch, [_row("musicas.custom_url:v")]) == {"custom_url": False}


def test_profile_without_edit_action_is_read_only_even_without_suffix(monkeypatch):
    assert _levels(monkeypatch, [_row("musicas.custom_url", authorization="v2:exibir")]) == {"custom_url": False}


def test_any_profile_with_edit_wins_over_view_only(monkeypatch):
    rows = [_row("musicas.custom_url:v"), _row("musicas.custom_url")]
    assert _levels(monkeypatch, rows) == {"custom_url": True}


def test_field_not_in_objeto_is_hidden(monkeypatch):
    assert _levels(monkeypatch, [_row("musicas.custom_letra")]) == {"custom_letra": True}


def test_objeto_field_uses_visualizar_alterar_levels():
    objeto = next(f for f in AUTHORIZATION_PROFILE_CONFIG.fields if f.key == "objeto")
    assert objeto.object_levels is True
    assert isinstance(objeto, AdminFieldConfig)


def test_core_menu_field_outside_objeto_is_hidden(monkeypatch):
    # Menu core (agenda) nao ignora o Objeto: campo fora do Objeto do perfil fica oculto.
    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (False, {"agenda_user"}, {"agenda_user"}))
    monkeypatch.setattr(af, "_menu_section_by_key_v1", lambda *a, **k: {})

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return [{"key": "agenda_user", "status": "ativo", "menu_origin": "agenda",
                     "authorization_level": "v2:exibir", "objeto": "agenda.custom_titulo_da_agenda:v"}]

    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Repo)
    levels = object_field_levels_v1(_S(), entity_id=1, user_id=4, menu_key="agenda")
    assert levels == {"custom_titulo_da_agenda": False}
