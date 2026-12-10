"""Mudar o nome de um menu sincroniza os textos visiveis iguais ao nome antigo."""

from appgenesis.admin_subprocesses.repositories import auth_profile_entity_store
from appgenesis.services.process_settings.menu_rename_sync import (
    sync_auth_profile_names_v1,
    sync_menu_config_labels_v1,
)
from appgenesis.services.profile import (
    build_menu_process_records_storage_key,
    parse_member_profile_fields,
    parse_menu_process_records,
    serialize_member_profile_fields,
    serialize_menu_process_records,
)


def test_menu_config_muda_so_textos_iguais_ao_nome_antigo():
    config = {
        "process_list_config": {"singular_label": "Membresia", "plural_label": "membresia", "sort_field": "custom_nome"},
        "additional_fields": [
            {"key": "custom_membresia_bp", "label": "Membresia", "field_type": "header"},
            {"key": "custom_contactos", "label": "Contactos", "field_type": "header"},
            {"key": "custom_membresia", "label": "Membresia", "field_type": "number"},
        ],
    }
    changes = sync_menu_config_labels_v1(config, "Membresia", "Colaborador")
    assert config["process_list_config"]["singular_label"] == "Colaborador"
    assert config["process_list_config"]["plural_label"] == "Colaborador"
    assert config["additional_fields"][0]["label"] == "Colaborador"
    assert config["additional_fields"][0]["key"] == "custom_membresia_bp"
    # Cabecalho com outro nome e campo normal (nao cabecalho) ficam.
    assert config["additional_fields"][1]["label"] == "Contactos"
    assert config["additional_fields"][2]["label"] == "Membresia"
    assert len(changes) == 3


def test_perfis_do_menu_com_nome_antigo_mudam(monkeypatch):
    records_key = build_menu_process_records_storage_key("perfil_de_autorizacao")
    records = [
        {"record_id": "1", "values": {"__key": "membresia", "__menu_origem": "membresia",
                                      "custom_perfil": "Membresia", "custom_nome_do_perfil": "Membresia"}},
        {"record_id": "2", "values": {"__key": "lider", "__menu_origem": "membresia",
                                      "custom_perfil": "Líder", "custom_nome_do_perfil": "Líder"}},
        {"record_id": "3", "values": {"__key": "outro", "__menu_origem": "musicas",
                                      "custom_perfil": "Membresia", "custom_nome_do_perfil": "Membresia"}},
    ]
    store = auth_profile_entity_store.EntityAuthProfileStore(
        entity_id=1,
        profile_custom_fields=serialize_member_profile_fields({records_key: serialize_menu_process_records(records)}),
    )
    saved = {}
    monkeypatch.setattr(auth_profile_entity_store, "load_entity_auth_profile_store_v1", lambda session, entity_id: store)
    monkeypatch.setattr(
        auth_profile_entity_store, "save_entity_auth_profile_store_v1", lambda session, s: saved.setdefault("store", s)
    )

    changes = sync_auth_profile_names_v1(None, 1, "membresia", "Membresia", "Colaborador")

    assert changes == ["perfil membresia"]
    result = parse_menu_process_records(parse_member_profile_fields(saved["store"].profile_custom_fields)[records_key])
    by_key = {row["values"]["__key"]: row["values"] for row in result}
    assert by_key["membresia"]["custom_perfil"] == "Colaborador"
    assert by_key["membresia"]["custom_nome_do_perfil"] == "Colaborador"
    assert by_key["membresia"]["__menu_origem"] == "membresia"
    assert by_key["lider"]["custom_perfil"] == "Líder"
    assert by_key["outro"]["custom_perfil"] == "Membresia"
