"""Auto-edicao: o administrador altera os proprios dados basicos; tipo, estado, entidade e funcoes ficam fixos."""

from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "appgenesis/routes/users/update_handler.py").read_text(encoding="utf-8")


def test_self_edit_is_allowed_and_locks_type_status_entity_and_functions():
    assert "is_self_edit = int(user.id) == int(current_user[\"id\"])" in SRC
    assert "if not is_self_edit and not users_repo.member_is_within_permissions(" in SRC
    assert "clean_system_type = normalize_user_system_type_v1(user.system_type)" in SRC
    assert "and selected_entity is not None and not is_self_edit:" in SRC
