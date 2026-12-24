"""Campo com auto_fill 'utilizador_logado' (ex.: Ausencias > Nome do colaborador)."""

from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import normalize_menu_process_additional_fields

ROOT = Path(__file__).resolve().parents[1]


def test_auto_fill_is_kept_for_text_fields_only():
    fields = normalize_menu_process_additional_fields([
        {"key": "custom_nome_colaborador", "label": "Nome do colaborador", "field_type": "nome", "auto_fill": "utilizador_logado"},
        {"key": "custom_data", "label": "Data", "field_type": "date", "auto_fill": "utilizador_logado"},
        {"key": "custom_outro", "label": "Outro", "field_type": "text", "auto_fill": "qualquer"},
    ])
    by_key = {f["key"]: f for f in fields}
    assert by_key["custom_nome_colaborador"]["auto_fill"] == "utilizador_logado"
    assert "auto_fill" not in by_key["custom_data"]
    assert "auto_fill" not in by_key["custom_outro"]


def test_server_ignores_submitted_value_and_form_locks_field():
    handler = (ROOT / "appgenesis/routes/profile/handlers/process_data.py").read_text(encoding="utf-8")
    assert 'current_process_values_by_field[field_key] = str(member.full_name or "").strip()' in handler
    service = (ROOT / "appgenesis/services/process_record_save.py").read_text(encoding="utf-8")
    assert "raw_value = _logged_user_full_name_v1(session, user_id)" in service
    js = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert "applyAutoFillLoggedUserV2(formEl);" in js and "inputEl.readOnly = true;" in js
