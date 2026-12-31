from __future__ import annotations

from appgenesis.admin_subprocesses.registry import (
    ADMIN_SISTEMA_CONFIG,
    LEGACY_ADMIN_TAB_KEY,
    UTILIZADOR_CONFIG,
)
from appgenesis.services.process_tabs import resolve_process_tabs_v1
from test_administrativo_seed_v1 import seeded_admin_setting
from appgenesis.use_cases.users.create_user import normalize_create_user_input_v1


def _normalize(**overrides):
    base = dict(
        full_name="Ana",
        primary_phone="912",
        email="ana@x.pt",
        entity_id="2",
        invite_delivery="email",
        system_profile="default",
    )
    base.update(overrides)
    return normalize_create_user_input_v1(**base)


def test_legado_profile_rejected_on_normal_user_form():
    payload = _normalize(system_profile="legado")
    assert payload.clean_system_type == "default"
    assert any("Administradores do sistema" in e for e in payload.errors)


def test_legacy_admin_form_accepts_legado_or_owner():
    assert _normalize(system_profile="owner", legacy_admin_form=True).clean_system_type == "owner"
    assert _normalize(system_profile="legado", legacy_admin_form=True).clean_system_type == "legado"
    payload = _normalize(system_profile="owner", legacy_admin_form=True)
    assert payload.errors == []


def test_legacy_admin_form_defaults_to_legado_for_other_profiles():
    assert _normalize(system_profile="default", legacy_admin_form=True).clean_system_type == "legado"
    assert _normalize(system_profile="super_user", legacy_admin_form=True).clean_system_type == "legado"


def test_owner_tab_listed_for_administrativo():
    keys = [t.key for t in resolve_process_tabs_v1("administrativo", [seeded_admin_setting()])]
    assert LEGACY_ADMIN_TAB_KEY in keys
    # Regra global A a Z: "Administradores do sistema" fica antes de "Utilizador".
    assert keys.index(LEGACY_ADMIN_TAB_KEY) < keys.index("utilizador")


def test_admin_config_reuses_user_config_without_profile_column():
    assert ADMIN_SISTEMA_CONFIG.key == LEGACY_ADMIN_TAB_KEY
    assert ADMIN_SISTEMA_CONFIG.repository_name == UTILIZADOR_CONFIG.repository_name
    assert "system_profile" not in [c.key for c in ADMIN_SISTEMA_CONFIG.columns]
    assert ADMIN_SISTEMA_CONFIG.default_target == "system-admins-card"


def test_utilizador_form_has_no_entity_dropdown():
    from pathlib import Path

    template = (Path(__file__).resolve().parents[1] / "templates" / "new_user.html").read_text(encoding="utf-8")
    # Utilizador (local) cria sempre na entidade do ator; so o Administrador do sistema escolhe entidade.
    assert 'id="create_user_entity_id"' not in template
    assert 'id="system_admin_entity_id"' in template


def test_create_entity_dropdown_only_for_legado_admin():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "appgenesis" / "use_cases" / "users" / "create_user.py").read_text(encoding="utf-8")
    assert 'if entity_permissions.get("can_manage_all_entities") and payload.clean_system_type == "legado":' in source


def test_editar_administrador_do_sistema_fica_na_propria_aba():
    # O link Editar nao pode apontar para o cartao do Utilizador (mudava a aba para Utilizador).
    assert ADMIN_SISTEMA_CONFIG.edit_target == "system-admins-card"
    assert "admin_tab=admin_sistema" in ADMIN_SISTEMA_CONFIG.edit_url_extra_params
    assert UTILIZADOR_CONFIG.edit_target == "edit-user-card"


def test_formulario_de_edicao_partilhado_serve_a_aba_administradores_do_sistema():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    template = (root / "templates" / "new_user.html").read_text(encoding="utf-8")
    script = (root / "static" / "js" / "modules" / "admin_subprocess_inline_editor_v1.js").read_text(encoding="utf-8")

    assert 'id="edit-user-card"' in template
    assert 'data-admin-inline-edit-for="admin_sistema"' in template
    assert "data-admin-inline-edit-for~=" in script


def test_gravar_edicao_volta_a_aba_de_origem():
    from appgenesis.routes.users.update_handler import _user_edit_return_hashes_v1

    assert _user_edit_return_hashes_v1("admin_sistema") == ("#system-admins-card", "#admin-system-admins-card")
    assert _user_edit_return_hashes_v1("utilizador") == ("#edit-user-card", "#create-user-card")
    assert _user_edit_return_hashes_v1("") == ("#edit-user-card", "#create-user-card")
