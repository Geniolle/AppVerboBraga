"""Perfil de autorizacao: opcoes do campo Condicao e Estado por ultimo."""

from pathlib import Path

from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_TECHNICAL_FIELDS

ROOT = Path(__file__).resolve().parents[1]


def test_condicao_field_after_authorization_with_its_options():
    keys = [f.key for f in AUTHORIZATION_PROFILE_TECHNICAL_FIELDS]
    assert keys.index("condicao") == keys.index("authorization_level") + 1
    cond = next(f for f in AUTHORIZATION_PROFILE_TECHNICAL_FIELDS if f.key == "condicao")
    assert cond.options == (
        ("todos_registos", "Todos os registos"),
        ("registo_utilizador", "Registo do utilizador"),
        ("departamento_funcao", "Registos do departamento da função"),
    )


def test_estado_is_ordered_last_in_css():
    css = (ROOT / "static/css/modules/admin_subprocesses_v1.css").read_text(encoding="utf-8")
    assert 'data-admin-subprocess-field-key="status"] {\n  order: 10;' in css
