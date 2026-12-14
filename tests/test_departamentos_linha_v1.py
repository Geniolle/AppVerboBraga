"""Clicar na linha de um departamento edita-o na aba Departamentos."""

from pathlib import Path
from urllib.parse import parse_qs

from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config


def test_link_de_edicao_leva_o_target_do_formulario():
    config = get_admin_subprocess_config("departamentos")
    params = parse_qs(config.edit_url_extra_params)
    assert params["target"] == [config.edit_target]
    assert params["admin_tab"] == ["departamentos"]


def test_formulario_marca_a_aba_departamentos():
    for path in ("static/js/modules/admin_target_registry_v1.js", "static/js/new_user/07_navigation.js"):
        assert '"#departamentos-form-card": "#departamentos-card"' in Path(path).read_text(encoding="utf-8")
