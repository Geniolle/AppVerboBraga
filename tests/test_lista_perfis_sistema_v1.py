from appgenesis.services.process_settings.list_service import (
    get_process_list_options_v1,
    normalize_menu_process_lists_v5,
)


def _config(item_values=None, status="ativo", items=None):
    return {
        "process_lists": [
            {
                "key": "list_perfis_no_sistema",
                "label": "Perfis no sistema",
                "items": items if items is not None else ["User", "Admin", "Super User", "Legado"],
                "status": status,
                "item_values": item_values
                if item_values is not None
                else {"User": "default", "Admin": "owner", "Super User": "super_user", "Legado": "legado"},
            }
        ]
    }


def test_opcoes_trazem_valor_interno_e_rotulo():
    assert get_process_list_options_v1(_config(), "list_perfis_no_sistema") == [
        ("default", "User"),
        ("owner", "Admin"),
        ("super_user", "Super User"),
        ("legado", "Legado"),
    ]


def test_rotulo_sem_valor_interno_fica_fora():
    config = _config(item_values={"User": "default"})
    assert get_process_list_options_v1(config, "list_perfis_no_sistema") == [("default", "User")]


def test_lista_inativa_nao_da_opcoes():
    assert get_process_list_options_v1(_config(status="inativo"), "list_perfis_no_sistema") == []


def test_valor_interno_e_normalizado_e_sem_rotulo_removido():
    items = normalize_menu_process_lists_v5(
        _config(item_values={"User": " Default ", "Fantasma": "x"})["process_lists"]
    )[0]
    assert items["item_values"] == {"User": "default"}


def test_lista_inexistente_devolve_vazio():
    assert get_process_list_options_v1(_config(), "list_nao_existe") == []
    assert get_process_list_options_v1(None, "list_perfis_no_sistema") == []


def test_seed_acrescenta_a_lista_sem_duplicar():
    from appgenesis.services.administrativo_seed_v1 import apply_administrativo_seed_v1
    from appgenesis.services.system_profiles import ensure_system_profile_list_v1

    seeded = apply_administrativo_seed_v1({})
    lists = [item for item in seeded["process_lists"] if item["key"] == "list_perfis_no_sistema"]
    assert len(lists) == 1
    assert get_process_list_options_v1(seeded, "list_perfis_no_sistema") == [
        ("default", "User"),
        ("owner", "Admin"),
        ("super_user", "Super User"),
        ("legado", "Legado"),
    ]
    again = ensure_system_profile_list_v1(seeded)
    assert len([i for i in again["process_lists"] if i["key"] == "list_perfis_no_sistema"]) == 1
