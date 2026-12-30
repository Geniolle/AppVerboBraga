from appgenesis.services import contactos_view as cv


def _setting():
    return {
        "key": "membresia",
        "process_quantity_fields": [
            {"key": cv.DEPARTMENT_RULE_KEY, "repeated_field_keys": ["custom_departamento", "custom_funcao"]},
            {"key": "mult_custom_nome_do_agregado", "repeated_field_keys": ["custom_nome_do_agregado"]},
        ],
        "process_visible_field_rows": [
            {"field_key": "custom_nome", "header_key": "custom_membresia_bp"},
            {"field_key": "custom_departamento", "header_key": "custom_membresia_bp"},
            {"field_key": "custom_funcao", "header_key": "custom_membresia_bp"},
        ],
        "process_field_options": [
            {"key": "custom_nome", "field_group": ""},
            {"key": "custom_departamento", "field_group": cv.DEPARTMENT_GROUP_KEY},
        ],
        "process_additional_fields": [
            {"key": cv.DEPARTMENT_GROUP_KEY, "field_type": "group"},
            {"key": "custom_funcao", "field_group": cv.DEPARTMENT_GROUP_KEY},
            {"key": "custom_nome_do_agregado"},
        ],
    }


def test_colaborador_sem_edicao_nao_ve_o_bloco_departamentais():
    s = _setting()
    cv.hide_department_block_without_edit_v1(s, {"custom_nome": False, "custom_departamento": False})
    assert all(q["key"] != cv.DEPARTMENT_RULE_KEY for q in s["process_quantity_fields"])
    assert [r["field_key"] for r in s["process_visible_field_rows"]] == ["custom_nome"]
    assert [i["key"] for i in s["process_additional_fields"]] == ["custom_nome_do_agregado"]
    assert [o["key"] for o in s["process_field_options"]] == ["custom_nome"]


def test_quem_pode_editar_mantem_o_bloco():
    s = _setting()
    cv.hide_department_block_without_edit_v1(s, {"custom_departamento": True})
    assert any(q["key"] == cv.DEPARTMENT_RULE_KEY for q in s["process_quantity_fields"])
    assert len(s["process_visible_field_rows"]) == 3


def test_sem_restricao_nao_muda_nada():
    s = _setting()
    cv.hide_department_block_without_edit_v1(s, None)
    assert len(s["process_quantity_fields"]) == 2
    assert len(s["process_visible_field_rows"]) == 3


def test_outro_menu_nao_muda():
    s = _setting()
    s["key"] = "meu_perfil"
    cv.hide_department_block_without_edit_v1(s, {})
    assert len(s["process_quantity_fields"]) == 2
