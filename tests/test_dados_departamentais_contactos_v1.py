from appgenesis.services.contactos_view import admin_field_keys, is_contactos_admin_item


def _item(key, **extra):
    return {"key": key, "label": key, "field_type": "list", **extra}


def test_flagged_meu_perfil_field_stays_admin_field():
    membresia = [_item("custom_departamento"), _item("custom_funcao")]
    meu_perfil = [
        {"key": "custom_dados_departamentais", "field_type": "header"},
        _item("custom_departamento", contactos_admin=True),
        _item("custom_funcao", contactos_admin=True),
    ]
    assert admin_field_keys(membresia, meu_perfil) == ["custom_departamento", "custom_funcao"]


def test_unflagged_meu_perfil_field_is_not_admin_field():
    membresia = [_item("custom_departamento"), _item("custom_cidade")]
    meu_perfil = [_item("custom_departamento")]
    assert admin_field_keys(membresia, meu_perfil) == ["custom_cidade"]


def test_is_contactos_admin_item():
    assert is_contactos_admin_item({"key": "custom_x", "contactos_admin": True})
    assert not is_contactos_admin_item({"key": "custom_x"})
    assert not is_contactos_admin_item("custom_x")


def test_normalizer_keeps_contactos_admin_flag():
    from appgenesis.services.process_settings.additional_field_service import normalize_menu_process_additional_fields

    rows = normalize_menu_process_additional_fields(
        [{"key": "custom_departamento", "label": "Departamento", "field_type": "list", "contactos_admin": True}]
    )
    assert rows[0].get("contactos_admin") is True



def test_meus_dados_reads_admin_value_written_by_contactos():
    from appgenesis.services.contactos_view import meus_dados_admin_values

    raw = {"contactos__departamento": "Louvor", "contactos__estado": "ativo", "custom_cidade": "X"}
    assert meus_dados_admin_values(raw) == {"custom_departamento": "Louvor"}


def test_meus_dados_mostra_blocos_de_contactos_so_leitura():
    from appgenesis.services.contactos_view import meus_dados_membresia_values

    raw = {
        "quantity__membresia__departamento_cargo": '[{"custom_departamento": "Crianças", "custom_funcao": "Colaborador"},'
        ' {"custom_departamento": "Louvor", "custom_funcao": "Líder"}]',
        "custom_cidade": "Braga",
    }
    assert meus_dados_membresia_values(raw) == {
        "custom_departamento": "Crianças, Louvor",
        "custom_funcao": "Colaborador, Líder",
    }


def test_meus_dados_ignora_bloco_invalido_ou_vazio():
    from appgenesis.services.contactos_view import meus_dados_membresia_values

    assert meus_dados_membresia_values({"quantity__membresia__departamento_cargo": "não é json"}) == {}
    assert meus_dados_membresia_values({"quantity__membresia__departamento_cargo": "[{}]"}) == {}
    assert meus_dados_membresia_values({"quantity__meu_perfil__x": '[{"custom_x": "1"}]'}) == {}
