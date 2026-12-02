"""Gravar perfil de autorizacao: menus de origem vem da entidade escolhida (copia de Musicas da 1001)."""


def test_auth_profile_save_reads_origin_menus_of_selected_entity():
    src = open("appgenesis/routes/profile/handlers/auth_profile.py", encoding="utf-8").read()
    assert "get_sidebar_menu_settings(\n            session,\n            active_entity_id=resolved_selected_entity_id," in src
