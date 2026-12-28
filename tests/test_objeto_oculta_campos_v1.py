"""Objeto de autorizacao: campos fora do objeto dos perfis do ator ficam ocultos."""

from unittest.mock import patch

from appgenesis.services import access_filter as af


class _S:
    def execute(self, *a, **k):
        class R:
            def scalar_one_or_none(self):
                return "default"

            def scalar(self):
                return 1001
        return R()


def _run(monkeypatch, objetos):
    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (False, {"musicas"}, {"musicas"}))
    monkeypatch.setattr(af, "_menu_section_by_key_v1", lambda *a, **k: {})
    rows = [{"key": "musicas", "status": "ativo", "menu_origin": "musicas", "authorization_level": "v2:exibir", "objeto": o} for o in objetos]

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return rows

    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Repo)
    return af.allowed_object_fields_v1(_S(), entity_id=1, user_id=4, menu_key="musicas")


def test_only_checked_fields_are_allowed(monkeypatch):
    assert _run(monkeypatch, ["custom_musica,custom_letra"]) == {"custom_musica", "custom_letra"}


def test_profile_without_objeto_gives_no_fields_default_deny(monkeypatch):
    # Default deny: perfil com exibir sem Objeto nao da campo nenhum.
    assert _run(monkeypatch, [""]) == set()


def test_new_format_and_legacy_values_both_work(monkeypatch):
    # "musicas.custom_x" (novo) e "custom_x" (antigo, do processo do perfil) valem para musicas.
    assert _run(monkeypatch, ["musicas.custom_status,custom_letra"]) == {"custom_status", "custom_letra"}
