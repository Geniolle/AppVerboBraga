"""Lista de Sessoes mostra so as criadas pela entidade atual; Default (sem dono) e da 1000."""

from appgenesis.services.sidebar_section_ownership import is_section_listed_for_entity_v1, is_section_visible_to_entity

OWNER_MAP = {"departamento": 1001}


def test_default_section_not_in_legado_list_but_still_in_menu():
    assert not is_section_listed_for_entity_v1(OWNER_MAP, "sistema", 1001)
    assert is_section_visible_to_entity(OWNER_MAP, "sistema", 1001)


def test_legado_list_shows_only_its_own_sections():
    assert is_section_listed_for_entity_v1(OWNER_MAP, "departamento", 1001)


def test_owner_list_shows_default_sections_only():
    assert is_section_listed_for_entity_v1(OWNER_MAP, "sistema", 1000)
    assert not is_section_listed_for_entity_v1(OWNER_MAP, "departamento", 1000)
