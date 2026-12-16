# Fonte "Departamentos do utilizador": so os de Meus dados; acesso a todos os menus ve todos.
from pathlib import Path

from appgenesis.services.page import _user_department_options_v1
from appgenesis.services.profile import normalize_process_list_source_type_v1, resolve_field_list_options_v1

OPTIONS = [{"value": name, "label": name, "status": "active"} for name in ("Crianças", "Louvor")]


def _values(own, sees_all=False):
    return [o["value"] for o in _user_department_options_v1(OPTIONS, own, sees_all=sees_all)]


def test_so_os_departamentos_do_utilizador():
    assert _values({"custom_departamento": "crianças"}) == ["Crianças"]
    assert _values({"contactos__departamento": "Louvor"}) == ["Louvor"]
    assert _values({}) == []
    assert _values({}, sees_all=True) == ["Crianças", "Louvor"]


def test_fonte_resolve_e_nao_vira_manual():
    assert normalize_process_list_source_type_v1("user_departments") == "user_departments"
    assert resolve_field_list_options_v1(
        active_entity_id=1, current_menu_key="agenda",
        field_definition={"key": "o", "field_type": "list", "list_source_type": "user_departments"},
        sidebar_menu_settings=[], user_department_options=OPTIONS[:1],
    ) == OPTIONS[:1]


def test_ecra_guarda_o_valor_gravado():
    js = (Path(__file__).resolve().parents[1] / "static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "applyUserDepartmentValueV1(selectEl, editDefaultValue)" in js
    assert "selectEl.add(new Option(value, value, true, true))" in js
    assert "options[1].defaultSelected = true" in js  # sobrevive ao reset() do formulario
    lists = (Path(__file__).resolve().parents[1] / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert lists.count("keepSavedDepartmentOptionV1(inputEl, normalizedValue);") == 2  # editar nao apaga o gravado


def test_departamentos_em_que_serve_entram_na_fonte():
    # Lider sem "Departamento" em Meus dados: as opcoes vem das linhas de Contactos (membership).
    assert [o["value"] for o in _user_department_options_v1(OPTIONS, {}, sees_all=False, member_department_names=["Louvor"])] == ["Louvor"]
    assert _values({}, sees_all=False) == []
